"""SwiftBasket API (FastAPI).

Run locally:
    uvicorn app.backend.main:app --reload --port 8000

All rows written by this app are APP-GENERATED data. App sessions use app_version 'web-1.0',
so they can always be told apart from the HISTORICAL-SYNTHETIC rows.
"""
from __future__ import annotations

import json
import os
import random
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.backend import experiments, recommender
from app.backend.db import close_pool, cursor, init_pool

APP_VERSION = "web-1.0"
DELIVERY_FEE_BELOW = 199.0
DELIVERY_FEE = 25.0
HANDLING_FEE = 19.0
ADMIN_TOKEN = os.environ.get("SWIFTBASKET_ADMIN_TOKEN", "local-admin")
ALLOW_FAULTS = os.environ.get("SWIFTBASKET_ALLOW_FAULTS", "0") == "1"
UI_EVENTS = {"home_view", "cart_viewed", "recommendation_module_viewed", "recommendation_clicked"}

@asynccontextmanager
async def lifespan(_: FastAPI):
    init_pool()
    yield
    close_pool()


app = FastAPI(title="SwiftBasket API", version="1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])

# user_id -> experience ('treatment' / 'control'), used only to label latency logs.
_experience_cache: dict[int, str] = {}


@app.middleware("http")
async def log_latency(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        latency = (time.perf_counter() - start) * 1000
        raw_user = request.headers.get("x-user-id") or request.query_params.get("user_id")
        user_id = int(raw_user) if raw_user and raw_user.isdigit() else None
        try:
            with cursor(commit=True) as cur:
                cur.execute("""INSERT INTO api_request_log (method, path, status_code, latency_ms, user_id, variant)
                               VALUES (%s, %s, %s, %s, %s, %s)""",
                            (request.method, request.url.path[:200], response.status_code, round(latency, 2),
                             user_id, _experience_cache.get(user_id) if user_id else None))
        except Exception:  # logging must never break a request
            pass
    return response


# ----------------------------------------------------------------------------- helpers

def get_user(cur, user_id: int) -> dict:
    cur.execute("""SELECT user_id, initial_city, initial_platform, is_serviceable, signup_completed_at,
                          acquisition_channel, is_internal
                   FROM users WHERE user_id = %s""", (user_id,))
    user = cur.fetchone()
    if user is None:
        raise HTTPException(404, "User not found")
    return user


def get_session(cur, session_id: int, user_id: int) -> dict:
    cur.execute("SELECT session_id, user_id, city, store_id FROM sessions WHERE session_id = %s AND user_id = %s",
                (session_id, user_id))
    session = cur.fetchone()
    if session is None:
        raise HTTPException(404, "Session not found for this user")
    return session


def log_event(cur, session: dict, name: str, *, product_id=None, search_id=None, checkout_id=None,
              payment_attempt_id=None, order_id=None, screen=None, properties: dict | None = None) -> None:
    cur.execute("""INSERT INTO events (user_id, session_id, event_name, event_timestamp, product_id, search_id,
                                       checkout_id, payment_attempt_id, order_id, store_id, screen_name,
                                       event_properties)
                   VALUES (%s, %s, %s, clock_timestamp(), %s, %s, %s, %s, %s, %s, %s, %s)""",
                (session["user_id"], session["session_id"], name, product_id, search_id, checkout_id,
                 payment_attempt_id, order_id, session["store_id"], screen, json.dumps(properties or {})))
    cur.execute("UPDATE sessions SET session_ended_at = clock_timestamp() WHERE session_id = %s",
                (session["session_id"],))


def parse_cart(raw: str | None) -> dict[int, int]:
    cart: dict[int, int] = {}
    if not raw:
        return cart
    for part in raw.split(","):
        if ":" in part:
            pid, qty = part.split(":", 1)
            if pid.strip().isdigit() and qty.strip().isdigit() and int(qty) > 0:
                cart[int(pid)] = int(qty)
    return cart


def fees_for(subtotal: float) -> tuple[float, float]:
    delivery = DELIVERY_FEE if subtotal < DELIVERY_FEE_BELOW else 0.0
    handling = HANDLING_FEE if subtotal < recommender.FREE_HANDLING_THRESHOLD else 0.0
    return delivery, handling


# ----------------------------------------------------------------------------- models

class SessionIn(BaseModel):
    user_id: int


class CartAddIn(BaseModel):
    user_id: int
    session_id: int
    product_id: int
    quantity: int = Field(1, ge=1, le=10)
    unit_price: float | None = None
    source: Literal["home_rec", "cart_rec", "search", "category", "product_page"] = "product_page"
    request_id: str | None = None


class EventIn(BaseModel):
    user_id: int
    session_id: int
    event_name: str
    product_id: int | None = None
    properties: dict = Field(default_factory=dict)


class CheckoutItem(BaseModel):
    product_id: int
    quantity: int = Field(1, ge=1, le=10)


class CheckoutIn(BaseModel):
    user_id: int
    session_id: int
    items: list[CheckoutItem]
    payment_method: Literal["UPI", "card", "wallet", "netbanking"] = "UPI"


class FlagUpdate(BaseModel):
    is_enabled: bool | None = None
    audience: Literal["internal", "all"] | None = None
    enrollment_percent: int | None = Field(None, ge=0, le=100)
    treatment_percent: int | None = Field(None, ge=0, le=100)
    updated_by: str = "admin"


# ----------------------------------------------------------------------------- routes

@app.get("/api/health")
def health():
    with cursor() as cur:
        cur.execute("SELECT 1 AS ok")
        cur.fetchone()
    return {"status": "ok"}


@app.get("/api/users/demo")
def demo_users():
    """A small, fixed set of users to log in as: new and returning users in each city."""
    with cursor() as cur:
        cur.execute("""
            WITH history AS (
                SELECT u.user_id, u.initial_city, u.acquisition_channel, u.is_internal,
                       (SELECT COUNT(*) FROM orders o WHERE o.user_id = u.user_id
                          AND o.final_status = 'delivered') AS past_orders
                FROM users u
                WHERE u.is_serviceable AND u.signup_completed_at IS NOT NULL
            ), picks AS (
                SELECT h.*, ROW_NUMBER() OVER (
                    PARTITION BY initial_city, (past_orders >= 2), is_internal ORDER BY user_id) AS rn
                FROM history h
                WHERE past_orders = 0 OR past_orders >= 2 OR is_internal
            )
            SELECT user_id, initial_city AS city, acquisition_channel, past_orders, is_internal
            FROM picks WHERE rn = 1
            ORDER BY is_internal DESC, city, past_orders""")
        return cur.fetchall()


@app.post("/api/sessions")
def start_session(body: SessionIn):
    with cursor(commit=True) as cur:
        user = get_user(cur, body.user_id)
        cur.execute("SELECT store_id, store_name FROM stores WHERE city = %s AND is_active ORDER BY store_id",
                    (user["initial_city"],))
        stores = cur.fetchall()
        store = random.Random(body.user_id).choice(stores) if stores and user["is_serviceable"] else None
        cur.execute("""INSERT INTO sessions (user_id, session_started_at, session_ended_at, platform, app_version,
                                             device_type, network_type, city, store_id)
                       VALUES (%s, clock_timestamp(), clock_timestamp(), %s, %s, 'web', NULL, %s, %s)
                       RETURNING session_id, user_id, city, store_id""",
                    (user["user_id"], user["initial_platform"], APP_VERSION, user["initial_city"],
                     store["store_id"] if store else None))
        session = cur.fetchone()
        log_event(cur, session, "app_open", screen="launch")
    flag = experiments.get_flag()
    variant, reason = experiments.get_or_create_assignment(user, flag)
    experience = experiments.experience_for(variant, flag)
    _experience_cache[user["user_id"]] = experience
    return {"session_id": session["session_id"], "user_id": user["user_id"], "city": user["initial_city"],
            "store": store["store_name"] if store else None, "serviceable": user["is_serviceable"],
            "experiment_id": flag.experiment_id, "variant": variant, "experience": experience,
            "assignment_reason": reason}


@app.get("/api/categories")
def categories():
    with cursor() as cur:
        cur.execute("""SELECT category, COUNT(*) AS products FROM products WHERE is_active
                       GROUP BY category ORDER BY category""")
        return cur.fetchall()


@app.get("/api/products")
def products(user_id: int, session_id: int, category: str | None = None, q: str | None = None,
             limit: int = Query(40, ge=1, le=100)):
    started = time.perf_counter()
    with cursor(commit=True) as cur:
        session = get_session(cur, session_id, user_id)
        sql = """SELECT product_id, product_name AS name, category, subcategory, brand,
                        base_selling_price::float AS price, mrp::float AS mrp
                 FROM products WHERE is_active"""
        params: list = []
        if category:
            sql += " AND category = %s"
            params.append(category)
        if q:
            sql += " AND (product_name ILIKE %s OR subcategory ILIKE %s OR category ILIKE %s)"
            params += [f"%{q}%"] * 3
        sql += " ORDER BY product_name, product_id LIMIT %s"
        params.append(limit)
        cur.execute(sql, params)
        rows = cur.fetchall()
        if q:
            response_ms = int((time.perf_counter() - started) * 1000)
            cur.execute("""INSERT INTO searches (user_id, session_id, searched_at, search_query, result_count,
                                                 response_time_ms)
                           VALUES (%s, %s, clock_timestamp(), %s, %s, %s) RETURNING search_id""",
                        (user_id, session_id, q[:200], len(rows), response_ms))
            search_id = cur.fetchone()["search_id"]
            log_event(cur, session, "search_submitted", search_id=search_id, screen="search")
            log_event(cur, session, "search_results_viewed", search_id=search_id, screen="search_results",
                      properties={"result_count": len(rows)})
            if not rows:
                log_event(cur, session, "zero_results_seen", search_id=search_id, screen="search_results")
        elif category:
            log_event(cur, session, "category_viewed", screen="category", properties={"category": category})
    return rows


@app.get("/api/products/{product_id}")
def product_detail(product_id: int, user_id: int, session_id: int, source: str = "category",
                   request_id: str | None = None):
    with cursor(commit=True) as cur:
        session = get_session(cur, session_id, user_id)
        cur.execute("""SELECT product_id, product_name AS name, category, subcategory, brand,
                              base_selling_price::float AS price, mrp::float AS mrp, is_active
                       FROM products WHERE product_id = %s""", (product_id,))
        product = cur.fetchone()
        if product is None:
            raise HTTPException(404, "Product not found")
        props = {"source": source}
        if request_id:
            props["request_id"] = request_id
        log_event(cur, session, "product_viewed", product_id=product_id, screen="product_detail", properties=props)
    return product


@app.post("/api/cart/add")
def cart_add(body: CartAddIn):
    with cursor(commit=True) as cur:
        session = get_session(cur, body.session_id, body.user_id)
        cur.execute("SELECT base_selling_price::float AS price FROM products WHERE product_id = %s AND is_active",
                    (body.product_id,))
        row = cur.fetchone()
        if row is None:
            raise HTTPException(404, "Product not available")
        props = {"quantity": body.quantity, "unit_price": row["price"], "source": body.source}
        if body.request_id:
            props["request_id"] = body.request_id
        log_event(cur, session, "add_to_cart", product_id=body.product_id, screen="product_detail", properties=props)
    return {"ok": True}


@app.post("/api/events")
def ui_event(body: EventIn):
    if body.event_name not in UI_EVENTS:
        raise HTTPException(422, f"Unknown UI event. Allowed: {sorted(UI_EVENTS)}")
    if body.event_name.startswith("recommendation_") and not body.properties.get("request_id"):
        raise HTTPException(422, "Recommendation events must include properties.request_id")
    with cursor(commit=True) as cur:
        session = get_session(cur, body.session_id, body.user_id)
        log_event(cur, session, body.event_name, product_id=body.product_id,
                  screen=body.properties.get("placement") or body.event_name.split("_")[0],
                  properties=body.properties)
    return {"ok": True}


@app.get("/api/recommendations")
def recommendations(user_id: int, session_id: int, placement: Literal["home", "cart"] = "home",
                    cart: str | None = None, debug_fail: bool = False):
    with cursor() as cur:
        user = get_user(cur, user_id)
        session = get_session(cur, session_id, user_id)
    flag = experiments.get_flag()
    variant, _ = experiments.get_or_create_assignment(user, flag)
    experience = experiments.experience_for(variant, flag)
    _experience_cache[user_id] = experience

    # Exposure: first time an assigned user reaches a screen where the two groups differ.
    if variant is not None:
        with cursor(commit=True) as cur:
            cur.execute("""SELECT 1 FROM events WHERE user_id = %s AND event_name = 'experiment_exposure'
                             AND event_properties->>'experiment_id' = %s LIMIT 1""",
                        (user_id, flag.experiment_id))
            if cur.fetchone() is None:
                log_event(cur, session, "experiment_exposure", screen=placement,
                          properties={"experiment_id": flag.experiment_id, "variant": variant})
                cur.execute("""UPDATE experiment_assignments SET first_exposed_at = clock_timestamp()
                               WHERE experiment_id = %s AND user_id = %s AND first_exposed_at IS NULL""",
                            (flag.experiment_id, user_id))

    if experience != "treatment":
        return {"enabled": False, "variant": variant, "placement": placement}

    started = time.perf_counter()
    status, result, error = "ok", None, None
    try:
        if debug_fail and ALLOW_FAULTS:
            raise RuntimeError("Injected failure for testing the error state")
        result = recommender.recommend(user_id, user["initial_city"], placement, parse_cart(cart))
        if not result.items:
            status = "empty"
    except Exception as exc:  # the page must keep working if ranking fails
        status, error = "error", str(exc)
    latency = (time.perf_counter() - started) * 1000
    items = [i.as_dict() for i in result.items] if result else []
    with cursor(commit=True) as cur:
        cur.execute("""INSERT INTO recommendation_requests (user_id, session_id, experiment_id, variant, placement,
                                                            strategy_version, status, items, latency_ms)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING request_id""",
                    (user_id, session_id, flag.experiment_id, variant, placement, recommender.STRATEGY_VERSION,
                     status, json.dumps(items), round(latency, 2)))
        request_id = str(cur.fetchone()["request_id"])
    body = {"enabled": True, "request_id": request_id, "variant": variant, "placement": placement,
            "status": status, "title": result.title if result else None,
            "message": result.message if result else None, "items": items,
            "strategy_version": recommender.STRATEGY_VERSION}
    if status == "error":
        body["error"] = "Suggestions are unavailable right now"
        return JSONResponse(status_code=503, content=body)
    return body


@app.post("/api/checkout")
def checkout(body: CheckoutIn):
    if not body.items:
        raise HTTPException(400, "Cart is empty")
    with cursor(commit=True) as cur:
        session = get_session(cur, body.session_id, body.user_id)
        if session["store_id"] is None:
            raise HTTPException(400, "We don't deliver to this area yet")
        ids = [i.product_id for i in body.items]
        cur.execute("""SELECT product_id, base_selling_price::float AS price FROM products
                       WHERE product_id = ANY(%s) AND is_active""", (ids,))
        prices = {r["product_id"]: r["price"] for r in cur.fetchall()}
        missing = [pid for pid in ids if pid not in prices]
        if missing:
            raise HTTPException(400, f"Products not available: {missing}")
        lines = [(i.product_id, i.quantity, prices[i.product_id]) for i in body.items]
        subtotal = round(sum(q * p for _, q, p in lines), 2)
        item_count = sum(q for _, q, _ in lines)
        if subtotal < recommender.MINIMUM_ORDER:
            raise HTTPException(400, f"Minimum order is ₹{recommender.MINIMUM_ORDER:.0f}. "
                                     f"Add ₹{recommender.MINIMUM_ORDER - subtotal:.0f} more.")
        delivery, handling = fees_for(subtotal)
        total = round(subtotal + delivery + handling, 2)
        eta = 20
        cur.execute("""INSERT INTO checkout_attempts (user_id, session_id, store_id, checkout_started_at,
                         checkout_ended_at, item_count, subtotal, delivery_fee, handling_fee, discount_amount,
                         total_payable, estimated_delivery_minutes, checkout_outcome, abandonment_stage)
                       VALUES (%s, %s, %s, clock_timestamp(), clock_timestamp(), %s, %s, %s, %s, 0, %s, %s,
                               'order_created', NULL)
                       RETURNING checkout_id""",
                    (body.user_id, body.session_id, session["store_id"], item_count, subtotal, delivery,
                     handling, total, eta))
        checkout_id = cur.fetchone()["checkout_id"]
        log_event(cur, session, "checkout_started", checkout_id=checkout_id, screen="checkout")
        log_event(cur, session, "fee_breakdown_viewed", checkout_id=checkout_id, screen="checkout",
                  properties={"handling_fee": handling, "delivery_fee": delivery, "total": total})
        cur.execute("""INSERT INTO payment_attempts (checkout_id, attempt_number, attempted_at, payment_method,
                         payment_provider, payment_status, amount, processing_time_ms)
                       VALUES (%s, 1, clock_timestamp(), %s, 'DemoPay', 'success', %s, 0)
                       RETURNING payment_attempt_id""", (checkout_id, body.payment_method, total))
        payment_id = cur.fetchone()["payment_attempt_id"]
        log_event(cur, session, "payment_attempted", checkout_id=checkout_id, payment_attempt_id=payment_id,
                  screen="payment", properties={"method": body.payment_method})
        log_event(cur, session, "payment_succeeded", checkout_id=checkout_id, payment_attempt_id=payment_id,
                  screen="payment")
        # Demo simplification: the order is recorded as delivered with delivered_at = placed + ETA.
        cur.execute("""INSERT INTO orders (checkout_id, user_id, store_id, order_placed_at, confirmed_at,
                         delivered_at, final_status, item_count, subtotal, delivery_fee, handling_fee,
                         discount_amount, order_value, refund_amount, refund_status, fulfillment_cost,
                         payment_processing_cost)
                       VALUES (%s, %s, %s, clock_timestamp(), clock_timestamp(),
                               clock_timestamp() + %s * INTERVAL '1 minute', 'delivered', %s, %s, %s, %s, 0, %s,
                               0, 'none', 43.00, %s)
                       RETURNING order_id, order_placed_at, delivered_at""",
                    (checkout_id, body.user_id, session["store_id"], eta, item_count, subtotal, delivery,
                     handling, total, round(total * (0.006 if body.payment_method == "UPI" else 0.012), 2)))
        order = cur.fetchone()
        for pid, qty, price in lines:
            cur.execute("""INSERT INTO order_items (order_id, product_id, quantity, unit_price, unit_cost,
                             item_discount, item_total, was_substituted, was_available_at_checkout)
                           VALUES (%s, %s, %s, %s, %s, 0, %s, FALSE, TRUE)""",
                        (order["order_id"], pid, qty, price, round(price * 0.68, 2), round(price * qty, 2)))
        for status, offset in [("placed", 0), ("confirmed", 1), ("delivered", eta)]:
            cur.execute("""INSERT INTO order_status_history (order_id, order_status, status_timestamp)
                           VALUES (%s, %s, %s::timestamptz + %s * INTERVAL '1 minute')""",
                        (order["order_id"], status, order["order_placed_at"], offset))
        log_event(cur, session, "order_placed", checkout_id=checkout_id, order_id=order["order_id"],
                  screen="order_confirmation", properties={"order_value": total})
    recommender.clear_cache()
    return {"order_id": order["order_id"], "subtotal": subtotal, "delivery_fee": delivery,
            "handling_fee": handling, "total": total, "item_count": item_count, "eta_minutes": eta}


@app.post("/api/orders/{order_id}/cancel")
def cancel_order(order_id: int, user_id: int):
    with cursor(commit=True) as cur:
        cur.execute("""UPDATE orders o SET final_status = 'cancelled_by_user', cancelled_at = clock_timestamp(),
                              delivered_at = NULL, cancellation_actor = 'user', cancellation_reason = 'changed_mind'
                       FROM sessions s, checkout_attempts c
                       WHERE o.order_id = %s AND o.user_id = %s AND o.final_status = 'delivered'
                         AND c.checkout_id = o.checkout_id AND s.session_id = c.session_id
                         AND s.app_version = %s
                       RETURNING o.order_id""", (order_id, user_id, APP_VERSION))
        if cur.fetchone() is None:
            raise HTTPException(400, "Only app-placed orders that are not already cancelled can be cancelled")
        cur.execute("DELETE FROM order_status_history WHERE order_id = %s AND order_status = 'delivered'", (order_id,))
        cur.execute("""INSERT INTO order_status_history (order_id, order_status, status_timestamp, reason_code)
                       VALUES (%s, 'cancelled', clock_timestamp(), 'changed_mind')""", (order_id,))
    return {"order_id": order_id, "final_status": "cancelled_by_user"}


@app.get("/api/orders")
def list_orders(user_id: int, limit: int = Query(10, ge=1, le=50)):
    with cursor() as cur:
        cur.execute("""SELECT order_id, order_placed_at, final_status, item_count, order_value::float AS total
                       FROM orders WHERE user_id = %s ORDER BY order_placed_at DESC LIMIT %s""", (user_id, limit))
        return cur.fetchall()


def _check_admin(token: str | None) -> None:
    if token != ADMIN_TOKEN:
        raise HTTPException(401, "Admin token required (header X-Admin-Token)")


@app.get("/api/admin/flags/smart_recommendations")
def read_flag(x_admin_token: str | None = Header(None)):
    _check_admin(x_admin_token)
    return experiments.get_flag().__dict__


@app.put("/api/admin/flags/smart_recommendations")
def write_flag(body: FlagUpdate, x_admin_token: str | None = Header(None)):
    _check_admin(x_admin_token)
    flag = experiments.update_flag(body.model_dump(), body.updated_by)
    _experience_cache.clear()
    return flag.__dict__


# Serve the built front end (app/frontend/dist) when it exists, e.g. inside Docker.
_dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        return FileResponse(_dist / "index.html")

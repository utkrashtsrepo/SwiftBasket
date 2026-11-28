"""Phase 8: SIMULATED 14-day experiment for smart_recs_v1.

THIS IS A SIMULATION. Its results are not real user behaviour. See simulation_assumptions.yaml.

What it does
1. Takes real historical traffic from 18-31 Jul 2026 (HISTORICAL-SYNTHETIC) and shifts it by 21 days,
   so the experiment window is 8-21 Aug 2026.
2. Splits users into control and treatment with the app's own hash function.
3. Replays control sessions exactly.
4. Replays treatment sessions and adds the assumed effects of the Home and Cart lists, using the
   real rules-v1 ranking code to choose which items are shown.
5. Writes everything into a separate PostgreSQL schema called `sim`, with the same tables as the app.
   The experiment SQL in sql/experiment/ then runs unchanged on `sim` (simulation) or `public` (app).

Run: python -m experimentation.simulate_experiment
"""
from __future__ import annotations

import io
import json
import uuid
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from analytics.db import connect
from app.backend.experiments import choose_variant
from app.backend.recommender import Product, rank_cart, rank_home, top_categories

ROOT = Path(__file__).resolve().parents[1]
CFG = yaml.safe_load((ROOT / "experimentation/simulation_assumptions.yaml").read_text())
SCHEMA = "sim"

# Sensitivity scenarios. "base" uses the assumptions file as written. The others scale every
# behavioural effect, to show how much the conclusion depends on the assumptions.
# "null" sets every effect to zero: an A/A test that checks the analysis does not invent a lift.
SCENARIOS = {"base": ("sim", 1.0), "pessimistic": ("sim_pessimistic", 0.25), "null": ("sim_null", 0.0)}
EFFECT_KEYS = [("home_module", "click_through_rate_week1"), ("home_module", "direct_add_rate"),
               ("cart_module", "blocked_cart_rescue_rate"), ("cart_module", "small_cart_addon_rate"),
               ("guardrail_effects", "cancellation_uplift_for_orders_with_rec_items")]


def apply_scenario(name: str) -> None:
    global SCHEMA
    SCHEMA, scale = SCENARIOS[name]
    for section, key in EFFECT_KEYS:
        CFG[section][key] = CFG[section][key] * scale
    CFG["scenario"] = name
    CFG["effect_scale"] = scale
DELIVERY_FEE, HANDLING_FEE = 25.0, 19.0


def q(conn, sql: str, params=None) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])


def fees(subtotal: float) -> tuple[float, float]:
    return (DELIVERY_FEE if subtotal < 199 else 0.0), (HANDLING_FEE if subtotal < 399 else 0.0)


def band_rate(subtotal: float) -> float:
    r = CFG["downstream"]["order_created_by_band"]
    if subtotal < 99:
        return r["below_99"]
    if subtotal < 199:
        return r["99_to_198"]
    if subtotal < 399:
        return r["199_to_398"]
    return r["399_plus"]


class Sim:
    def __init__(self):
        self.rng = np.random.default_rng(CFG["seed"])
        self.shift = pd.Timedelta(days=CFG["shift_days"])
        self.hs = pd.Timestamp(CFG["history_window_start"], tz="UTC")
        self.he = pd.Timestamp(CFG["history_window_end"], tz="UTC")
        self.ws, self.we = self.hs + self.shift, self.he + self.shift
        self.log = defaultdict(int)

    # ------------------------------------------------------------------ load
    def load(self):
        conn = connect()
        hist = "(app_version <> 'web-1.0')"
        self.users = q(conn, "SELECT * FROM users")
        self.products = q(conn, "SELECT * FROM products")
        self.stores = q(conn, "SELECT * FROM stores")
        self.sessions = q(conn, f"""SELECT * FROM sessions WHERE session_started_at >= %s
                                    AND session_started_at < %s AND {hist}""", (self.hs, self.he))
        self.events = q(conn, f"""SELECT e.* FROM events e JOIN sessions s USING (session_id)
                                  WHERE s.session_started_at >= %s AND s.session_started_at < %s AND {hist}""",
                        (self.hs, self.he))
        self.checkouts = q(conn, f"""SELECT c.* FROM checkout_attempts c JOIN sessions s USING (session_id)
                                     WHERE s.session_started_at >= %s AND s.session_started_at < %s AND {hist}""",
                           (self.hs, self.he))
        self.orders = q(conn, "SELECT o.* FROM orders o WHERE o.order_placed_at < %s", (self.he,))
        # Inputs for the ranking, using ONLY data from before the window (no peeking at the future).
        self.pref_rows = q(conn, """
            WITH a AS (
                SELECT e.user_id, e.product_id,
                       CASE e.event_name WHEN 'product_viewed' THEN 1 ELSE 2 END AS w
                FROM events e
                WHERE e.event_name IN ('product_viewed', 'add_to_cart') AND e.product_id IS NOT NULL
                  AND e.event_timestamp < %(hs)s
                UNION ALL
                SELECT o.user_id, oi.product_id, 3 FROM orders o JOIN order_items oi USING (order_id)
                WHERE o.final_status = 'delivered' AND o.order_placed_at < %(hs)s
            )
            SELECT a.user_id, p.category, SUM(a.w) AS weight
            FROM a JOIN products p USING (product_id) GROUP BY 1, 2""", {"hs": self.hs})
        self.pop_rows = q(conn, """
            WITH recent AS (
                SELECT oi.product_id, oi.quantity, st.city
                FROM order_items oi JOIN orders o USING (order_id) JOIN stores st ON st.store_id = o.store_id
                WHERE o.final_status = 'delivered' AND o.order_placed_at < %s
                ORDER BY o.order_placed_at DESC LIMIT 5000)
            SELECT product_id, city, SUM(quantity) AS units FROM recent GROUP BY 1, 2""", (self.hs,))
        conn.close()

        self.catalog = [Product(int(r.product_id), r.product_name, r.category, float(r.base_selling_price))
                        for r in self.products.itertuples() if r.is_active]
        self.prefs = defaultdict(dict)
        for r in self.pref_rows.itertuples():
            self.prefs[int(r.user_id)][r.category] = float(r.weight)
        national = self.pop_rows.groupby("product_id")["units"].sum()
        self.popularity = {}
        for city in self.stores["city"].unique():
            local = self.pop_rows[self.pop_rows["city"] == city].set_index("product_id")["units"]
            self.popularity[city] = {pid: float(local.get(pid, 0)) + 0.5 * float(national.get(pid, 0))
                                     for pid in national.index}
        self.price = {p.product_id: p.price for p in self.catalog}

    # ------------------------------------------------------------------ shift + assign
    def prepare(self):
        s = self.shift
        for col in ["first_seen_at", "signup_completed_at"]:
            self.users[col] = pd.to_datetime(self.users[col], utc=True) + s
        for col in ["session_started_at", "session_ended_at"]:
            self.sessions[col] = pd.to_datetime(self.sessions[col], utc=True) + s
        self.events["event_timestamp"] = pd.to_datetime(self.events["event_timestamp"], utc=True) + s
        self.events["event_properties"] = self.events["event_properties"].map(
            lambda v: v if isinstance(v, str) else json.dumps(v or {}))
        self.events["search_id"] = None
        self.events["payment_attempt_id"] = None
        for col in ["checkout_started_at", "checkout_ended_at"]:
            self.checkouts[col] = pd.to_datetime(self.checkouts[col], utc=True) + s
        for col in ["order_placed_at", "confirmed_at", "delivered_at", "cancelled_at"]:
            self.orders[col] = pd.to_datetime(self.orders[col], utc=True) + s
        self.orders["has_rec_item"] = False

        u = self.users.set_index("user_id")
        first = self.sessions.groupby("user_id")["session_started_at"].min()
        eligible = [uid for uid in first.index if u.at[uid, "is_serviceable"] and pd.notna(u.at[uid, "signup_completed_at"])]
        rows = []
        for i, uid in enumerate(sorted(eligible), start=1):
            variant = choose_variant(int(uid), CFG["experiment_id"], 50)
            assigned = first[uid]
            rows.append({"assignment_id": i, "experiment_id": CFG["experiment_id"], "user_id": int(uid),
                         "variant": variant, "assigned_at": assigned,
                         "first_exposed_at": assigned + pd.Timedelta(seconds=9),
                         "eligibility_reason": "serviceable_signed_up_user"})
        self.assignments = pd.DataFrame(rows)
        self.variant = dict(zip(self.assignments.user_id, self.assignments.variant))

        self.next_id = {
            "event": int(self.events["event_id"].max()) + 1_000_000,
            "checkout": int(self.checkouts["checkout_id"].max()) + 1_000_000,
            "order": int(self.orders["order_id"].max()) + 1_000_000,
        }
        self.new_events, self.new_checkouts, self.new_orders = [], [], []
        self.rec_requests, self.api_log = [], []

    def nid(self, kind: str) -> int:
        self.next_id[kind] += 1
        return self.next_id[kind]

    def event(self, sess, name, ts, product_id=None, checkout_id=None, order_id=None, props=None, screen=None):
        row = {"event_id": self.nid("event"), "user_id": int(sess.user_id), "session_id": int(sess.session_id),
               "event_name": name, "event_timestamp": ts, "product_id": product_id, "search_id": None,
               "checkout_id": checkout_id, "payment_attempt_id": None, "order_id": order_id,
               "store_id": sess.store_id, "screen_name": screen, "event_properties": json.dumps(props or {})}
        self.new_events.append(row)
        return row

    def latency(self, ts, path, uid, variant, median, sigma):
        self.api_log.append({"method": "GET", "path": path, "status_code": 200,
                             "latency_ms": round(float(self.rng.lognormal(np.log(median), sigma)), 2),
                             "user_id": uid, "variant": variant, "logged_at": ts})

    def rec_request(self, sess, placement, items, ts, variant):
        rid = str(uuid.UUID(int=int(self.rng.integers(0, 2**63)) << 64 | int(self.rng.integers(0, 2**63))))
        lat = float(self.rng.lognormal(np.log(CFG["latency_ms"]["recommendations_median"]),
                                       CFG["latency_ms"]["recommendations_sigma"]))
        self.rec_requests.append({
            "request_id": rid, "user_id": int(sess.user_id), "session_id": int(sess.session_id),
            "experiment_id": CFG["experiment_id"], "variant": variant, "placement": placement,
            "strategy_version": "rules-v1", "status": "ok" if items else "empty",
            "items": json.dumps([i.as_dict() for i in items]), "latency_ms": round(lat, 2), "served_at": ts})
        self.api_log.append({"method": "GET", "path": "/api/recommendations", "status_code": 200,
                             "latency_ms": round(lat + 2.0, 2), "user_id": int(sess.user_id),
                             "variant": variant, "logged_at": ts})
        return rid

    # ------------------------------------------------------------------ order creation helpers
    def create_order(self, sess, checkout_id, subtotal, items, ts, has_rec):
        delivery, handling = fees(subtotal)
        total = round(subtotal + delivery + handling, 2)
        p_deliver = CFG["downstream"]["delivered_given_created"]
        if has_rec:
            p_deliver -= CFG["guardrail_effects"]["cancellation_uplift_for_orders_with_rec_items"]
        delivered = self.rng.random() < p_deliver
        status = "delivered" if delivered else str(self.rng.choice(
            ["cancelled_by_user", "cancelled_by_store", "delivery_failed"], p=[0.35, 0.37, 0.28]))
        oid = self.nid("order")
        self.new_orders.append({
            "order_id": oid, "checkout_id": checkout_id, "user_id": int(sess.user_id), "store_id": sess.store_id,
            "order_placed_at": ts, "confirmed_at": ts + pd.Timedelta(minutes=2),
            "delivered_at": ts + pd.Timedelta(minutes=22) if delivered else None,
            "cancelled_at": None if delivered or status == "delivery_failed" else ts + pd.Timedelta(minutes=6),
            "final_status": status, "item_count": items, "subtotal": round(subtotal, 2),
            "delivery_fee": delivery, "handling_fee": handling, "discount_amount": 0.0, "order_value": total,
            "refund_amount": 0.0, "refund_status": "none", "fulfillment_cost": 43.0,
            "payment_processing_cost": round(total * 0.006, 2),
            "cancellation_actor": None if delivered or status == "delivery_failed" else status.split("_")[-1],
            "cancellation_reason": None if delivered else "changed_mind", "has_rec_item": has_rec})
        self.event(sess, "order_placed", ts, checkout_id=checkout_id, order_id=oid,
                   props={"order_value": total}, screen="order_confirmation")
        self.log["orders_created_by_treatment"] += 1
        return oid

    def new_checkout(self, sess, subtotal, items, ts, outcome):
        cid = self.nid("checkout")
        delivery, handling = fees(subtotal)
        self.new_checkouts.append({
            "checkout_id": cid, "user_id": int(sess.user_id), "session_id": int(sess.session_id),
            "store_id": sess.store_id, "checkout_started_at": ts, "checkout_ended_at": ts + pd.Timedelta(seconds=40),
            "item_count": items, "subtotal": round(subtotal, 2), "delivery_fee": delivery, "handling_fee": handling,
            "discount_amount": 0.0, "total_payable": round(subtotal + delivery + handling, 2),
            "estimated_delivery_minutes": 22, "checkout_outcome": outcome,
            "abandonment_stage": "fee_review" if outcome == "abandoned" else None})
        self.event(sess, "checkout_started", ts, checkout_id=cid, screen="checkout")
        self.event(sess, "fee_breakdown_viewed", ts + pd.Timedelta(seconds=8), checkout_id=cid, screen="checkout",
                   props={"handling_fee": handling, "delivery_fee": delivery})
        if outcome != "abandoned":
            self.event(sess, "payment_attempted", ts + pd.Timedelta(seconds=30), checkout_id=cid, screen="payment")
            self.event(sess, "payment_succeeded" if outcome == "order_created" else "payment_failed",
                       ts + pd.Timedelta(seconds=33), checkout_id=cid, screen="payment")
        return cid

    def pick_gap_item(self, uid, city, subtotal, exclude):
        res = rank_cart(self.catalog, self.popularity[city], self.user_prefs(uid), city, subtotal, exclude)
        return res.items

    def user_prefs(self, uid):
        return top_categories(self.prefs.get(uid, {}))

    # ------------------------------------------------------------------ main loop
    def run(self):
        cfg_h, cfg_c = CFG["home_module"], CFG["cart_module"]
        noise = CFG["tracking_noise"]
        lat = CFG["latency_ms"]
        ev_by_session = {sid: g for sid, g in self.events.groupby("session_id")}
        ck_by_session = {sid: g.sort_values("checkout_started_at") for sid, g in self.checkouts.groupby("session_id")}
        order_index = {cid: i for i, cid in self.orders["checkout_id"].items()}
        home_cache: dict[int, list] = {}
        exposed: set[int] = set()

        for sess in self.sessions.sort_values("session_started_at").itertuples(index=False):
            uid = int(sess.user_id)
            variant = self.variant.get(uid)
            t0 = sess.session_started_at
            for _ in range(3):
                self.latency(t0, "/api/other", uid, variant, lat["other_api_median"], lat["other_api_sigma"])
            if variant is None:
                continue
            evs = ev_by_session.get(sess.session_id)
            home_ts = t0 + pd.Timedelta(seconds=8)
            if uid not in exposed:
                exposed.add(uid)
                self.event(sess, "experiment_exposure", home_ts + pd.Timedelta(seconds=1), screen="home",
                           props={"experiment_id": CFG["experiment_id"], "variant": variant})
            if variant == "control":
                self.latency(home_ts, "/api/recommendations", uid, variant, 2.0, 0.4)  # returns enabled=false
                continue

            # ---------------- treatment: Home list
            city = sess.city
            if uid not in home_cache:
                home_cache[uid] = rank_home(self.catalog, self.popularity[city], self.user_prefs(uid), city).items
            items = home_cache[uid]
            rid = self.rec_request(sess, "home", items, home_ts, variant)
            if not items:
                continue
            if self.rng.random() >= noise["missing_module_view_event_rate"]:
                self.event(sess, "recommendation_module_viewed", home_ts + pd.Timedelta(seconds=2), screen="home",
                           props={"request_id": rid, "placement": "home", "item_count": len(items),
                                  "product_ids": [i.product.product_id for i in items]})
            else:
                self.log["module_view_events_dropped"] += 1
            week2 = home_ts >= self.ws + pd.Timedelta(days=7)
            ctr = cfg_h["click_through_rate_week1"] * (cfg_h["week2_ctr_multiplier"] if week2 else 1.0)
            weights = np.array([1 / i.rank for i in items])
            weights /= weights.sum()
            added = None
            t = home_ts + pd.Timedelta(seconds=4)
            if self.rng.random() < ctr:
                item = items[int(self.rng.choice(len(items), p=weights))]
                click = self.event(sess, "recommendation_clicked", t, product_id=item.product.product_id, screen="home",
                                   props={"request_id": rid, "placement": "home", "rank": item.rank})
                self.log["home_clicks"] += 1
                if self.rng.random() < noise["duplicate_click_event_rate"]:
                    dup = dict(click, event_id=self.nid("event"))
                    self.new_events.append(dup)
                    self.log["duplicate_click_events_injected"] += 1
                self.event(sess, "product_viewed", t + pd.Timedelta(seconds=2), product_id=item.product.product_id,
                           screen="product_detail", props={"source": "home_rec", "request_id": rid})
                if self.rng.random() < cfg_h["clicked_item_add_to_cart"]:
                    added = item
            if added is None and self.rng.random() < cfg_h["direct_add_rate"]:
                added = items[int(self.rng.choice(len(items), p=weights))]
                self.log["home_direct_adds"] += 1
            if added is not None:
                self.event(sess, "add_to_cart", t + pd.Timedelta(seconds=5), product_id=added.product.product_id,
                           screen="home", props={"source": "home_rec", "request_id": rid, "quantity": 1,
                                                 "unit_price": added.product.price})
                self.log["home_rec_adds"] += 1

            # ---------------- treatment: Cart list
            hist = ck_by_session.get(sess.session_id)
            has_cart = evs is not None and (evs["event_name"] == "cart_viewed").any()
            if hist is not None and len(hist):
                ck_idx = hist.index[0]
                ck = self.checkouts.loc[ck_idx]
                old_sub = float(ck["subtotal"])
                sub = old_sub + (added.product.price if added else 0.0)
                n_items = int(ck["item_count"]) + (1 if added else 0)
                ts_cart = ck["checkout_started_at"] - pd.Timedelta(seconds=10)
                cart_items, extra = self.cart_module(sess, sub, ts_cart, variant, exclude=set())
                if extra is not None:
                    sub += extra.product.price
                    n_items += 1
                rec_in_cart = added is not None or extra is not None
                if sub == old_sub:
                    continue
                d, h = fees(sub)
                disc = float(ck["discount_amount"])
                self.checkouts.loc[ck_idx, ["subtotal", "item_count", "delivery_fee", "handling_fee", "total_payable"]] = [
                    round(sub, 2), n_items, d, h, round(sub + d + h - disc, 2)]
                if ck["checkout_outcome"] == "order_created" and ck["checkout_id"] in order_index:
                    oi = order_index[ck["checkout_id"]]
                    self.orders.loc[oi, ["subtotal", "item_count", "delivery_fee", "handling_fee", "order_value",
                                         "has_rec_item"]] = [round(sub, 2), n_items, d, h, round(sub + d + h - float(self.orders.at[oi, "discount_amount"]), 2), True]
                    self.log["existing_orders_with_added_items"] += 1
                    if (self.orders.at[oi, "final_status"] == "delivered" and self.rng.random()
                            < CFG["guardrail_effects"]["cancellation_uplift_for_orders_with_rec_items"]):
                        self.orders.loc[oi, ["final_status", "delivered_at", "cancelled_at", "cancellation_actor",
                                             "cancellation_reason"]] = ["cancelled_by_user", None,
                                                                        self.orders.at[oi, "order_placed_at"] + pd.Timedelta(minutes=5),
                                                                        "user", "changed_mind"]
                        self.log["cancellations_added"] += 1
                elif old_sub < 99 <= sub:
                    self.log["blocked_carts_now_above_minimum"] += 1
                    if self.rng.random() < band_rate(sub):
                        self.checkouts.loc[ck_idx, ["checkout_outcome", "abandonment_stage"]] = ["order_created", None]
                        ts_o = ck["checkout_started_at"] + pd.Timedelta(seconds=40)
                        self.event(sess, "payment_attempted", ts_o - pd.Timedelta(seconds=6), checkout_id=int(ck["checkout_id"]), screen="payment")
                        self.event(sess, "payment_succeeded", ts_o - pd.Timedelta(seconds=3), checkout_id=int(ck["checkout_id"]), screen="payment")
                        self.create_order(sess, int(ck["checkout_id"]), sub, n_items, ts_o, rec_in_cart)
                        self.log["blocked_carts_rescued_to_order"] += 1
            elif added is not None and not has_cart:
                # A brand-new cart created by the Home list.
                sub, n_items = added.product.price, 1
                ts_cart = t + pd.Timedelta(seconds=15)
                self.event(sess, "cart_viewed", ts_cart, screen="cart",
                           props={"subtotal": round(sub, 2), "item_count": 1})
                _, extra = self.cart_module(sess, sub, ts_cart, variant, exclude={added.product.product_id})
                if extra is not None:
                    sub += extra.product.price
                    n_items += 1
                self.log["new_carts_from_home_list"] += 1
                if self.rng.random() < CFG["downstream"]["cart_to_checkout"]:
                    created = self.rng.random() < band_rate(sub)
                    ts_ck = ts_cart + pd.Timedelta(seconds=20)
                    outcome = "order_created" if created else "abandoned"
                    cid = self.new_checkout(sess, sub, n_items, ts_ck, outcome)
                    if created:
                        self.create_order(sess, cid, sub, n_items, ts_ck + pd.Timedelta(seconds=40), True)

    def cart_module(self, sess, subtotal, ts, variant, exclude):
        uid, city = int(sess.user_id), sess.city
        items = self.pick_gap_item(uid, city, subtotal, exclude)
        rid = self.rec_request(sess, "cart", items, ts, variant)
        if not items:
            return items, None
        if self.rng.random() >= CFG["tracking_noise"]["missing_module_view_event_rate"]:
            self.event(sess, "recommendation_module_viewed", ts + pd.Timedelta(seconds=1), screen="cart",
                       props={"request_id": rid, "placement": "cart", "item_count": len(items),
                              "product_ids": [i.product.product_id for i in items]})
        chosen = None
        if subtotal < 99 and self.rng.random() < CFG["cart_module"]["blocked_cart_rescue_rate"]:
            chosen = next((i for i in items if i.product.price >= 99 - subtotal), None)
        elif 99 <= subtotal < 399 and self.rng.random() < CFG["cart_module"]["small_cart_addon_rate"]:
            chosen = items[0]
        if chosen is not None:
            self.event(sess, "add_to_cart", ts + pd.Timedelta(seconds=4), product_id=chosen.product.product_id,
                       screen="cart", props={"source": "cart_rec", "request_id": rid, "quantity": 1,
                                             "unit_price": chosen.product.price})
            self.log["cart_rec_adds"] += 1
        return items, chosen

    # ------------------------------------------------------------------ write
    def write(self):
        events = pd.concat([self.events, pd.DataFrame(self.new_events)], ignore_index=True)
        checkouts = pd.concat([self.checkouts, pd.DataFrame(self.new_checkouts)], ignore_index=True)
        orders = pd.concat([self.orders, pd.DataFrame(self.new_orders)], ignore_index=True).drop(columns=["has_rec_item"])
        # Keep only events that belong to sessions we copied (all of them do) and IDs as integers.
        tables = {
            "users": self.users, "stores": self.stores, "products": self.products, "sessions": self.sessions,
            "checkout_attempts": checkouts, "orders": orders, "experiment_assignments": self.assignments,
            "events": events, "recommendation_requests": pd.DataFrame(self.rec_requests),
            "api_request_log": pd.DataFrame(self.api_log),
        }
        conn = connect()
        with conn, conn.cursor() as cur:
            cur.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE; CREATE SCHEMA {SCHEMA}; SET search_path TO {SCHEMA};")
            cur.execute((ROOT / "sql/schema/01_create_schema.sql").read_text())
            # Same tables as the app, but without foreign keys (the simulation copies only part of the history).
            cur.execute(f"""DO $$ DECLARE r record; BEGIN
                FOR r IN SELECT conrelid::regclass AS t, conname FROM pg_constraint c
                         JOIN pg_namespace n ON n.oid = c.connamespace
                         WHERE n.nspname = '{SCHEMA}' AND c.contype = 'f' LOOP
                    EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', r.t, r.conname);
                END LOOP; END $$;""")
            cur.execute((ROOT / "sql/schema/10_app_extensions.sql").read_text())
            cur.execute("""UPDATE experiment_registry SET starts_at = %s, ends_at = %s,
                           description = description || ' (SIMULATED)' WHERE experiment_id = %s""",
                        (self.ws, self.we, CFG["experiment_id"]))
            for name, frame in tables.items():
                frame = frame.copy()
                for col in frame.columns:
                    if (col.endswith("_id") and col not in {"request_id", "experiment_id"}) or col in {"item_count", "attempt_number",
                                                                                 "estimated_delivery_minutes", "status_code"}:
                        if frame[col].dtype.kind in "fO":
                            frame[col] = pd.to_numeric(frame[col], errors="coerce").astype("Int64")
                buf = io.StringIO()
                frame.to_csv(buf, index=False)
                buf.seek(0)
                cur.copy_expert(f"COPY {name} ({','.join(frame.columns)}) FROM STDIN WITH CSV HEADER NULL ''", buf)
            cur.execute("ANALYZE")
        conn.close()

        summary = {
            "data_label": "SIMULATED-EXPERIMENT (not real user behaviour)",
            "scenario": CFG.get("scenario", "base"), "effect_scale": CFG.get("effect_scale", 1.0),
            "schema": SCHEMA,
            "experiment_id": CFG["experiment_id"],
            "window": [str(self.ws.date()), str((self.we - pd.Timedelta(days=1)).date())],
            "replayed_history_window": [CFG["history_window_start"], CFG["history_window_end"]],
            "assigned_users": int(len(self.assignments)),
            "assigned_by_variant": self.assignments["variant"].value_counts().to_dict(),
            "injected_effects_log": dict(self.log),
            "note": "injected_effects_log is the ground truth of what the simulation changed. The analysis "
                    "never reads it. Compare it with the analysis to check the analysis finds what was injected.",
        }
        suffix = "" if SCHEMA == "sim" else "_" + SCHEMA.replace("sim_", "")
        out = ROOT / f"outputs/experiment/simulation_log{suffix}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(summary, indent=2, default=str))
        print(json.dumps(summary, indent=2, default=str))


def main(scenario: str = "base"):
    apply_scenario(scenario)
    sim = Sim()
    sim.load()
    sim.prepare()
    sim.run()
    sim.write()


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", choices=list(SCENARIOS) + ["all"], default="all")
    a = ap.parse_args()
    if a.scenario == "all":
        import subprocess
        import sys

        for name in SCENARIOS:  # separate processes so each scenario starts from the same file
            subprocess.run([sys.executable, "-m", "experimentation.simulate_experiment", "--scenario", name], check=True)
    else:
        main(a.scenario)

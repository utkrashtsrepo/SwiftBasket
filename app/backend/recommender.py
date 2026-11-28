"""Smart Product Recommendations, strategy `rules-v1`.

This is a transparent, rule-based ranking. It is NOT a machine learning model.
The rules follow PRD section 13:

  score = 0.6 * category_match + 0.4 * popularity_percentile (+ cart gap bonus)

The pure ranking functions at the top take plain Python data, so they are easy to unit test.
The data-access functions at the bottom read from PostgreSQL.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from app.backend.db import cursor

STRATEGY_VERSION = "rules-v1"
MINIMUM_ORDER = 99.0
FREE_HANDLING_THRESHOLD = 399.0
HOME_SIZE = 8
HOME_PREFERRED_MAX = 6
CART_SIZE = 6
MAX_PER_CATEGORY_FILL = 2
GAP_MATCH_WINDOW = 60.0
ACTION_WEIGHTS = {"product_viewed": 1, "add_to_cart": 2, "ordered": 3}
PREFERENCE_ACTIONS = 100
POPULARITY_ORDER_LINES = 5000
CACHE_SECONDS = 600


@dataclass(frozen=True)
class Product:
    product_id: int
    name: str
    category: str
    price: float


@dataclass
class Recommendation:
    product: Product
    rank: int
    reason: str
    score: float

    def as_dict(self) -> dict:
        return {
            "product_id": self.product.product_id, "name": self.product.name,
            "category": self.product.category, "price": self.product.price,
            "rank": self.rank, "reason": self.reason, "score": round(self.score, 4),
        }


@dataclass
class RankingResult:
    title: str
    message: str | None
    items: list[Recommendation] = field(default_factory=list)


# ----------------------------------------------------------------------------- pure logic

def top_categories(weighted_actions: dict[str, float], k: int = 2) -> list[str]:
    """Return the user's top k categories by weighted action count (ties broken by name)."""
    ranked = sorted(((w, c) for c, w in weighted_actions.items() if w > 0), key=lambda x: (-x[0], x[1]))
    return [c for _, c in ranked[:k]]


def category_match(category: str, preferred: list[str]) -> float:
    if preferred and category == preferred[0]:
        return 1.0
    if len(preferred) > 1 and category == preferred[1]:
        return 0.7
    return 0.0


def popularity_percentiles(products: list[Product], raw: dict[int, float]) -> dict[int, float]:
    """Turn raw popularity into a 0-1 percentile so it is on the same scale as category match."""
    if not products:
        return {}
    ordered = sorted(products, key=lambda p: (raw.get(p.product_id, 0.0), -p.product_id))
    n = len(ordered)
    return {p.product_id: (i / (n - 1) if n > 1 else 1.0) for i, p in enumerate(ordered)}


def dedupe_by_name(products: list[Product], raw_popularity: dict[int, float]) -> list[Product]:
    """Several product IDs share one name in the catalogue. Keep the most popular per name."""
    best: dict[str, Product] = {}
    for p in products:
        current = best.get(p.name)
        if current is None or (raw_popularity.get(p.product_id, 0), -p.product_id) > (
                raw_popularity.get(current.product_id, 0), -current.product_id):
            best[p.name] = p
    return sorted(best.values(), key=lambda p: p.product_id)


def cart_gap(subtotal: float) -> tuple[float | None, str | None]:
    """Return (gap in rupees, threshold label) for the next threshold the cart has not reached."""
    if subtotal < MINIMUM_ORDER:
        return round(MINIMUM_ORDER - subtotal, 2), "minimum"
    if subtotal < FREE_HANDLING_THRESHOLD:
        return round(FREE_HANDLING_THRESHOLD - subtotal, 2), "free_handling"
    return None, None


def gap_message(subtotal: float) -> str | None:
    gap, kind = cart_gap(subtotal)
    if kind == "minimum":
        return f"Add ₹{gap:.0f} more to place your order"
    if kind == "free_handling":
        return f"Add ₹{gap:.0f} more to remove the handling fee"
    return None


def _candidates(catalog: list[Product], raw_popularity: dict[int, float], exclude: set[int]) -> list[Product]:
    usable = [p for p in catalog if p.product_id not in exclude]
    return dedupe_by_name(usable, raw_popularity)


def rank_home(catalog: list[Product], raw_popularity: dict[int, float], preferred: list[str],
              city: str, exclude: set[int] | None = None, size: int = HOME_SIZE) -> RankingResult:
    candidates = _candidates(catalog, raw_popularity, exclude or set())
    pct = popularity_percentiles(candidates, raw_popularity)

    def score(p: Product) -> float:
        return 0.6 * category_match(p.category, preferred) + 0.4 * pct[p.product_id]

    chosen: list[tuple[Product, str]] = []
    # Up to 6 items from preferred categories, alternating between them.
    queues = [sorted([p for p in candidates if p.category == c], key=lambda p: (-score(p), p.product_id))
              for c in preferred]
    while len(chosen) < min(HOME_PREFERRED_MAX, size) and any(queues):
        for q in queues:
            if q and len(chosen) < min(HOME_PREFERRED_MAX, size):
                p = q.pop(0)
                chosen.append((p, f"Because you like {p.category}"))
    # Fill with city-popular items from other categories, max 2 per category.
    taken = {p.product_id for p, _ in chosen}
    per_category: dict[str, int] = {}
    for p in sorted(candidates, key=lambda p: (-pct[p.product_id], p.product_id)):
        if len(chosen) >= size:
            break
        if p.product_id in taken or p.category in preferred:
            continue
        if per_category.get(p.category, 0) >= MAX_PER_CATEGORY_FILL:
            continue
        per_category[p.category] = per_category.get(p.category, 0) + 1
        chosen.append((p, f"Popular in {city}"))
    items = [Recommendation(p, i + 1, reason, score(p)) for i, (p, reason) in enumerate(chosen)]
    return RankingResult(title="Picked for you", message=None, items=items)


def rank_cart(catalog: list[Product], raw_popularity: dict[int, float], preferred: list[str],
              city: str, subtotal: float, exclude: set[int] | None = None,
              size: int = CART_SIZE) -> RankingResult:
    candidates = _candidates(catalog, raw_popularity, exclude or set())
    pct = popularity_percentiles(candidates, raw_popularity)
    gap, kind = cart_gap(subtotal)

    def parts(p: Product) -> tuple[float, str]:
        match = category_match(p.category, preferred)
        base = 0.6 * match + 0.4 * pct[p.product_id]
        if gap is not None and gap <= p.price <= gap + GAP_MATCH_WINDOW:
            reason = "Takes you past ₹99" if kind == "minimum" else "Removes the handling fee"
            return base + 0.5, reason
        if gap is not None and p.price < gap:
            base += 0.2
        reason = f"Because you like {p.category}" if match > 0 else f"Popular in {city}"
        return base, reason

    scored = sorted(((parts(p), p) for p in candidates), key=lambda x: (-x[0][0], x[1].product_id))
    items = [Recommendation(p, i + 1, reason, s) for i, ((s, reason), p) in enumerate(scored[:size])]
    return RankingResult(title="Complete your basket", message=gap_message(subtotal), items=items)


# ----------------------------------------------------------------------------- data access

_cache: dict[str, tuple[float, object]] = {}


def _cached(key: str, loader):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = loader()
    _cache[key] = (time.time(), value)
    return value


def clear_cache() -> None:
    _cache.clear()


def load_catalog() -> list[Product]:
    def load():
        with cursor() as cur:
            cur.execute("""SELECT product_id, product_name, category, base_selling_price
                           FROM products WHERE is_active ORDER BY product_id""")
            return [Product(r["product_id"], r["product_name"], r["category"], float(r["base_selling_price"]))
                    for r in cur.fetchall()]
    return _cached("catalog", load)


def load_popularity(city: str) -> dict[int, float]:
    """City units + 0.5 x national units, over the most recent successful order lines.

    A volume window (latest N order lines) is used instead of a date window. The historical
    data ends on 7 Aug 2026 but the app runs today, so a date window would be empty.
    """
    def load():
        with cursor() as cur:
            cur.execute("""
                WITH recent AS (
                    SELECT oi.product_id, oi.quantity, st.city
                    FROM order_items oi
                    JOIN orders o USING (order_id)
                    JOIN stores st ON st.store_id = o.store_id
                    WHERE o.final_status = 'delivered'
                    ORDER BY o.order_placed_at DESC, oi.order_item_id DESC
                    LIMIT %s
                )
                SELECT product_id,
                       SUM(quantity) FILTER (WHERE city = %s) AS city_units,
                       SUM(quantity)                           AS national_units
                FROM recent GROUP BY product_id""", (POPULARITY_ORDER_LINES, city))
            return {r["product_id"]: float(r["city_units"] or 0) + 0.5 * float(r["national_units"] or 0)
                    for r in cur.fetchall()}
    return _cached(f"popularity:{city}", load)


def load_category_weights(user_id: int) -> dict[str, float]:
    """Weighted actions per category over the user's most recent product actions.

    A volume window (latest N actions) is used, not a date window, for the same reason as
    load_popularity: historical activity ends in Aug 2026 and app activity happens today.
    """
    with cursor() as cur:
        cur.execute("""
            WITH actions AS (
                SELECT e.product_id, e.event_timestamp AS at,
                       CASE e.event_name WHEN 'product_viewed' THEN %(w_view)s ELSE %(w_cart)s END AS weight
                FROM events e
                WHERE e.user_id = %(u)s
                  AND e.event_name IN ('product_viewed', 'add_to_cart')
                  AND e.product_id IS NOT NULL
                UNION ALL
                SELECT oi.product_id, o.order_placed_at, %(w_order)s
                FROM orders o JOIN order_items oi USING (order_id)
                WHERE o.user_id = %(u)s AND o.final_status = 'delivered'
            ), recent AS (
                SELECT * FROM actions ORDER BY at DESC LIMIT %(n)s
            )
            SELECT p.category, SUM(r.weight) AS weight
            FROM recent r JOIN products p USING (product_id)
            GROUP BY p.category""",
                    {"u": user_id, "w_view": ACTION_WEIGHTS["product_viewed"],
                     "w_cart": ACTION_WEIGHTS["add_to_cart"], "w_order": ACTION_WEIGHTS["ordered"],
                     "n": PREFERENCE_ACTIONS})
        return {r["category"]: float(r["weight"]) for r in cur.fetchall()}


def recommend(user_id: int, city: str, placement: str, cart: dict[int, int]) -> RankingResult:
    catalog = load_catalog()
    popularity = load_popularity(city)
    preferred = top_categories(load_category_weights(user_id))
    exclude = set(cart)
    if placement == "home":
        return rank_home(catalog, popularity, preferred, city, exclude)
    prices = {p.product_id: p.price for p in catalog}
    subtotal = sum(prices.get(pid, 0) * qty for pid, qty in cart.items())
    return rank_cart(catalog, popularity, preferred, city, subtotal, exclude)

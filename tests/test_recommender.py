"""Unit tests for the rules-v1 ranking (pure functions, no database)."""
from app.backend.recommender import (
    Product, cart_gap, dedupe_by_name, gap_message, rank_cart, rank_home, top_categories,
)

CATALOG = [
    Product(1, "Masala Chips 52 g", "Snacks", 20.0),
    Product(2, "Salted Chips 90 g", "Snacks", 35.0),
    Product(3, "Aloo Bhujia 200 g", "Snacks", 60.0),
    Product(4, "Toned Milk 1 L", "Dairy and breakfast", 56.0),
    Product(5, "Brown Bread 400 g", "Dairy and breakfast", 45.0),
    Product(6, "Oats 1 kg", "Dairy and breakfast", 210.0),
    Product(7, "Orange Juice 1 L", "Beverages", 110.0),
    Product(8, "Cola 750 ml", "Beverages", 40.0),
    Product(9, "Dish Wash 500 ml", "Household care", 99.0),
    Product(10, "Floor Cleaner 1 L", "Household care", 180.0),
    Product(11, "Shampoo 180 ml", "Personal care", 150.0),
    Product(12, "Masala Chips 52 g", "Snacks", 20.0),   # duplicate name of product 1
]
POP = {1: 50, 2: 40, 3: 10, 4: 90, 5: 70, 6: 5, 7: 30, 8: 60, 9: 20, 10: 15, 11: 25, 12: 5}


def test_top_categories_orders_by_weight_and_limits_to_two():
    assert top_categories({"Snacks": 5, "Beverages": 9, "Baby care": 1}) == ["Beverages", "Snacks"]
    assert top_categories({}) == []
    assert top_categories({"Snacks": 0}) == []


def test_dedupe_keeps_most_popular_product_per_name():
    kept = dedupe_by_name(CATALOG, POP)
    names = [p.name for p in kept]
    assert len(names) == len(set(names))
    assert 1 in {p.product_id for p in kept} and 12 not in {p.product_id for p in kept}


def test_home_cold_start_uses_city_popularity_with_category_cap():
    result = rank_home(CATALOG, POP, preferred=[], city="Pune")
    assert len(result.items) == 8
    assert all(i.reason == "Popular in Pune" for i in result.items)
    per_cat = {}
    for i in result.items:
        per_cat[i.product.category] = per_cat.get(i.product.category, 0) + 1
    assert max(per_cat.values()) <= 2


def test_home_alternates_preferred_categories_first():
    result = rank_home(CATALOG, POP, preferred=["Dairy and breakfast", "Snacks"], city="Pune")
    first = [i.product.category for i in result.items[:4]]
    assert first == ["Dairy and breakfast", "Snacks", "Dairy and breakfast", "Snacks"]
    assert result.items[0].reason == "Because you like Dairy and breakfast"
    assert [i.rank for i in result.items] == list(range(1, len(result.items) + 1))


def test_home_excludes_cart_items_and_has_no_duplicates():
    result = rank_home(CATALOG, POP, preferred=["Snacks"], city="Pune", exclude={1, 4})
    ids = {i.product.product_id for i in result.items}
    names = [i.product.name for i in result.items]
    assert 1 not in ids and 4 not in ids
    assert len(names) == len(set(names))


def test_cart_gap_thresholds():
    assert cart_gap(52) == (47, "minimum")
    assert cart_gap(250) == (149, "free_handling")
    assert cart_gap(400) == (None, None)
    assert gap_message(52) == "Add ₹47 more to place your order"
    assert gap_message(250) == "Add ₹149 more to remove the handling fee"
    assert gap_message(500) is None


def test_cart_prefers_items_that_close_the_minimum_gap():
    # cart = Masala Chips (20) + Cola (40) -> subtotal 60, gap 39 -> window 39..99
    result = rank_cart(CATALOG, POP, preferred=["Snacks"], city="Pune", subtotal=60, exclude={1, 8})
    top = result.items[0]
    assert 39 <= top.product.price <= 99
    assert top.reason == "Takes you past ₹99"
    assert result.message == "Add ₹39 more to place your order"
    assert len(result.items) <= 6


def test_cart_free_handling_reason():
    result = rank_cart(CATALOG, POP, preferred=[], city="Pune", subtotal=250)
    reasons = {i.reason for i in result.items}
    assert "Removes the handling fee" in reasons

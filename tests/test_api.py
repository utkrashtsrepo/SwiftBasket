"""API tests against a small generated test database (see conftest.py)."""
import psycopg2
import pytest

from app.backend.experiments import choose_variant


def _query(url, sql, params=()):
    with psycopg2.connect(url) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def _eligible_user(url, variant, offset=0):
    rows = _query(url, """SELECT user_id FROM users WHERE is_serviceable AND signup_completed_at IS NOT NULL
                          AND user_id NOT IN (SELECT user_id FROM experiment_assignments
                                              WHERE experiment_id = 'smart_recs_v1')
                          ORDER BY user_id""")
    matches = [r[0] for r in rows if choose_variant(r[0], "smart_recs_v1", 50) == variant]
    return matches[offset]


def _start(client, user_id):
    r = client.post("/api/sessions", json={"user_id": user_id})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(autouse=True)
def _flag_on(client, admin_headers):
    client.put("/api/admin/flags/smart_recommendations", headers=admin_headers,
               json={"is_enabled": True, "audience": "all", "enrollment_percent": 100, "treatment_percent": 50})
    yield


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_treatment_user_gets_logged_recommendations(client, test_db):
    uid = _eligible_user(test_db, "treatment")
    s = _start(client, uid)
    assert s["variant"] == "treatment" and s["experience"] == "treatment"
    r = client.get("/api/recommendations", params={"user_id": uid, "session_id": s["session_id"], "placement": "home"})
    body = r.json()
    assert r.status_code == 200 and body["enabled"] and body["status"] == "ok"
    assert 1 <= len(body["items"]) <= 8
    assert all(i["reason"] for i in body["items"])
    names = [i["name"] for i in body["items"]]
    assert len(names) == len(set(names))
    rows = _query(test_db, "SELECT status, placement FROM recommendation_requests WHERE request_id = %s",
                  (body["request_id"],))
    assert rows == [("ok", "home")]


def test_control_user_gets_nothing(client, test_db):
    uid = _eligible_user(test_db, "control")
    s = _start(client, uid)
    r = client.get("/api/recommendations", params={"user_id": uid, "session_id": s["session_id"]})
    assert r.json()["enabled"] is False
    assert _query(test_db, "SELECT COUNT(*) FROM recommendation_requests WHERE user_id = %s", (uid,)) == [(0,)]


def test_assignment_is_persistent_even_if_split_changes(client, test_db, admin_headers):
    uid = _eligible_user(test_db, "treatment", offset=1)
    first = _start(client, uid)["variant"]
    client.put("/api/admin/flags/smart_recommendations", headers=admin_headers, json={"treatment_percent": 0})
    assert _start(client, uid)["variant"] == first == "treatment"
    assert _query(test_db, """SELECT COUNT(*) FROM experiment_assignments
                              WHERE experiment_id = 'smart_recs_v1' AND user_id = %s""", (uid,)) == [(1,)]


def test_exposure_logged_once_for_both_groups(client, test_db):
    for variant in ("treatment", "control"):
        uid = _eligible_user(test_db, variant, offset=2)
        s = _start(client, uid)
        for _ in range(2):
            client.get("/api/recommendations", params={"user_id": uid, "session_id": s["session_id"]})
        rows = _query(test_db, """SELECT event_properties->>'variant' FROM events
                                  WHERE user_id = %s AND event_name = 'experiment_exposure'""", (uid,))
        assert rows == [(variant,)]


def test_kill_switch(client, test_db, admin_headers):
    uid = _eligible_user(test_db, "treatment", offset=3)
    s = _start(client, uid)
    client.put("/api/admin/flags/smart_recommendations", headers=admin_headers, json={"is_enabled": False})
    r = client.get("/api/recommendations", params={"user_id": uid, "session_id": s["session_id"]})
    assert r.json()["enabled"] is False


def test_admin_requires_token(client):
    assert client.get("/api/admin/flags/smart_recommendations").status_code == 401


def test_ineligible_user_not_assigned(client, test_db):
    uid = _query(test_db, "SELECT user_id FROM users WHERE NOT is_serviceable ORDER BY user_id LIMIT 1")[0][0]
    s = _start(client, uid)
    assert s["variant"] is None and s["assignment_reason"] == "not_serviceable"


def test_cart_recommendations_close_the_gap(client, test_db):
    uid = _eligible_user(test_db, "treatment", offset=4)
    s = _start(client, uid)
    cheap = _query(test_db, """SELECT product_id, base_selling_price FROM products WHERE is_active
                               AND base_selling_price BETWEEN 30 AND 60 ORDER BY product_id LIMIT 1""")[0]
    r = client.get("/api/recommendations", params={"user_id": uid, "session_id": s["session_id"],
                                                   "placement": "cart", "cart": f"{cheap[0]}:1"})
    body = r.json()
    gap = 99 - float(cheap[1])
    assert body["message"] == f"Add ₹{gap:.0f} more to place your order"
    assert cheap[0] not in {i["product_id"] for i in body["items"]}
    assert body["items"][0]["reason"] == "Takes you past ₹99"


def test_error_state_is_logged(client, test_db):
    uid = _eligible_user(test_db, "treatment", offset=5)
    s = _start(client, uid)
    r = client.get("/api/recommendations", params={"user_id": uid, "session_id": s["session_id"], "debug_fail": True})
    assert r.status_code == 503 and r.json()["status"] == "error"
    assert _query(test_db, "SELECT status FROM recommendation_requests WHERE request_id = %s",
                  (r.json()["request_id"],)) == [("error",)]


def test_checkout_rules(client, test_db):
    uid = _eligible_user(test_db, "control", offset=6)
    s = _start(client, uid)
    small = _query(test_db, "SELECT product_id FROM products WHERE is_active AND base_selling_price < 40 LIMIT 1")[0][0]
    r = client.post("/api/checkout", json={"user_id": uid, "session_id": s["session_id"],
                                           "items": [{"product_id": small, "quantity": 1}]})
    assert r.status_code == 400 and "Minimum order" in r.json()["detail"]

    mid = _query(test_db, """SELECT product_id, base_selling_price FROM products WHERE is_active
                             AND base_selling_price BETWEEN 120 AND 180 LIMIT 1""")[0]
    r = client.post("/api/checkout", json={"user_id": uid, "session_id": s["session_id"],
                                           "items": [{"product_id": mid[0], "quantity": 2}]})
    assert r.status_code == 200, r.text
    order = r.json()
    subtotal = round(float(mid[1]) * 2, 2)
    assert order["subtotal"] == subtotal
    assert order["delivery_fee"] == (25.0 if subtotal < 199 else 0.0)
    assert order["handling_fee"] == (19.0 if subtotal < 399 else 0.0)
    assert order["total"] == round(subtotal + order["delivery_fee"] + order["handling_fee"], 2)
    events = [e[0] for e in _query(test_db, """SELECT event_name FROM events WHERE session_id = %s
                                               ORDER BY event_id""", (s["session_id"],))]
    assert events[-1] == "order_placed" and "checkout_started" in events

    cancel = client.post(f"/api/orders/{order['order_id']}/cancel", params={"user_id": uid})
    assert cancel.json()["final_status"] == "cancelled_by_user"


def test_recommendation_events_need_request_id(client, test_db):
    uid = _eligible_user(test_db, "treatment", offset=7)
    s = _start(client, uid)
    bad = client.post("/api/events", json={"user_id": uid, "session_id": s["session_id"],
                                           "event_name": "recommendation_clicked", "properties": {}})
    assert bad.status_code == 422
    unknown = client.post("/api/events", json={"user_id": uid, "session_id": s["session_id"],
                                               "event_name": "made_up_event"})
    assert unknown.status_code == 422


def test_every_api_call_is_latency_logged(client, test_db):
    before = _query(test_db, "SELECT COUNT(*) FROM api_request_log")[0][0]
    client.get("/api/categories")
    after = _query(test_db, "SELECT COUNT(*) FROM api_request_log")[0][0]
    assert after == before + 1

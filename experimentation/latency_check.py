"""Load check for the recommendation API (PRD AC-12: p95 server time under 150 ms).

Start the API first, then run:
    python -m experimentation.latency_check --requests 300
Results are APP-GENERATED and are written to outputs/metrics/latency_check.json.
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

import httpx
import numpy as np

from analytics.db import connect
from app.backend.experiments import choose_variant

ROOT = Path(__file__).resolve().parents[1]


def main(base: str, n: int) -> dict:
    conn = connect()
    with conn.cursor() as cur:
        cur.execute("""SELECT user_id FROM users WHERE is_serviceable AND signup_completed_at IS NOT NULL
                       ORDER BY user_id LIMIT 4000""")
        users = [r[0] for r in cur.fetchall() if choose_variant(r[0], "smart_recs_v1", 50) == "treatment"][:60]
        cur.execute("SELECT product_id, base_selling_price FROM products WHERE is_active")
        products = cur.fetchall()
    rng = random.Random(1)
    client = httpx.Client(base_url=base, timeout=10)
    sessions = {u: client.post("/api/sessions", json={"user_id": u}).json() for u in users}
    started = time.time()
    for _ in range(n):
        u = rng.choice(users)
        placement = rng.choice(["home", "cart"])
        cart = ",".join(f"{p}:1" for p, _ in rng.sample(products, rng.randint(1, 3))) if placement == "cart" else ""
        client.get("/api/recommendations", params={"user_id": u, "session_id": sessions[u]["session_id"],
                                                   "placement": placement, "cart": cart})
    with conn.cursor() as cur:
        cur.execute("""SELECT latency_ms FROM recommendation_requests
                       WHERE served_at >= to_timestamp(%s) ORDER BY served_at""", (started,))
        server = np.array([float(r[0]) for r in cur.fetchall()])
        cur.execute("""SELECT latency_ms FROM api_request_log WHERE path = '/api/recommendations'
                       AND logged_at >= to_timestamp(%s)""", (started,))
        endpoint = np.array([float(r[0]) for r in cur.fetchall()])
    conn.close()
    result = {
        "data_label": "APP-GENERATED (scripted load check against the local API)",
        "requests": int(len(server)),
        "ranking_p50_ms": round(float(np.percentile(server, 50)), 1),
        "ranking_p95_ms": round(float(np.percentile(server, 95)), 1),
        "endpoint_p50_ms": round(float(np.percentile(endpoint, 50)), 1),
        "endpoint_p95_ms": round(float(np.percentile(endpoint, 95)), 1),
        "endpoint_p99_ms": round(float(np.percentile(endpoint, 99)), 1),
        "target_p95_ms": 150,
    }
    result["passes"] = result["endpoint_p95_ms"] < 150
    out = ROOT / "outputs/metrics/latency_check.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--requests", type=int, default=300)
    a = ap.parse_args()
    main(a.base, a.requests)

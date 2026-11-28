"""Database helpers shared by the loader, the SQL runner, the simulation and the app.

The project uses PostgreSQL as the system of record. Set SWIFTBASKET_DB_URL to point
at your database. The default matches docker-compose.yml.
"""
from __future__ import annotations

import os

import psycopg2

DEFAULT_DB_URL = "postgresql://swiftbasket:swiftbasket@localhost:5432/swiftbasket"


def db_url() -> str:
    return os.environ.get("SWIFTBASKET_DB_URL", DEFAULT_DB_URL)


def connect(url: str | None = None):
    conn = psycopg2.connect(url or db_url())
    with conn.cursor() as cur:
        cur.execute("SET TIME ZONE 'UTC'")
    conn.commit()
    return conn

"""One-time setup used by Docker and `make setup`.

1. Generates the synthetic historical dataset if data/generated is empty (about 1 minute).
2. Loads it into PostgreSQL if the database has no `users` table yet.

Safe to run again: it skips steps that are already done. Use --force to reload.
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import psycopg2

from analytics.db import connect

ROOT = Path(__file__).resolve().parents[1]


def wait_for_db(seconds: int = 60) -> None:
    deadline = time.time() + seconds
    while True:
        try:
            connect().close()
            return
        except psycopg2.OperationalError:
            if time.time() > deadline:
                raise
            time.sleep(2)


def main(force: bool = False) -> None:
    wait_for_db()
    generated = ROOT / "data/generated"
    if force or not (generated / "events.csv").exists():
        from data.generator.generate import run_generation

        print("Generating synthetic historical data (seed 42)...")
        run_generation(ROOT / "config/generation_config.yaml", ROOT / "data")
    conn = connect()
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.users') IS NOT NULL")
        loaded = cur.fetchone()[0]
    conn.close()
    if force or not loaded:
        from analytics.load_data import load

        print("Loading data into PostgreSQL...")
        load()
    else:
        print("Database already loaded. Use --force to reload.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    main(ap.parse_args().force)

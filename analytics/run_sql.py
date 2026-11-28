"""Run a SQL file (or a folder of SQL files) and save every named query result as CSV.

Each query in a file starts with a marker line:
    -- @name: funnel_new_users_7d

Usage:
    python -m analytics.run_sql sql/discovery              # all files, PostgreSQL
    python -m analytics.run_sql sql/metrics --schema sim   # run against the simulation schema
    python -m analytics.run_sql sql/discovery --engine duckdb   # no database needed

Results go to outputs/<folder name>/<query name>.csv (or --out).
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MARKER = re.compile(r"^--\s*@name:\s*(\w+)\s*$", re.MULTILINE)

DUCKDB_TABLES = [
    "users", "stores", "products", "sessions", "searches", "checkout_attempts",
    "payment_attempts", "orders", "order_items", "order_status_history",
    "experiment_assignments", "events",
]


def split_queries(text: str) -> list[tuple[str, str]]:
    parts = MARKER.split(text)
    queries = []
    for i in range(1, len(parts), 2):
        sql = parts[i + 1].strip().rstrip(";").strip()
        if sql:
            queries.append((parts[i], sql))
    return queries


def _duckdb_connection():
    import duckdb

    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    for table in DUCKDB_TABLES:
        path = ROOT / "data/generated" / f"{table}.csv"
        con.execute(f"CREATE VIEW {table} AS SELECT * FROM read_csv_auto('{path.as_posix()}')")
    return con


def run(paths: list[Path], engine: str = "postgres", schema: str = "public",
        out: Path | None = None, quiet: bool = False) -> dict[str, pd.DataFrame]:
    files: list[Path] = []
    for p in paths:
        files.extend(sorted(p.glob("*.sql")) if p.is_dir() else [p])
    results: dict[str, pd.DataFrame] = {}

    if engine == "duckdb":
        con = _duckdb_connection()
        execute = lambda sql: con.execute(sql).df()  # noqa: E731
    else:
        from analytics.db import connect

        con = connect()
        with con.cursor() as cur:
            cur.execute(f"SET search_path TO {schema}, public")

        def execute(sql: str) -> pd.DataFrame:
            with con.cursor() as cur:
                cur.execute(sql)
                cols = [d[0] for d in cur.description]
                return pd.DataFrame(cur.fetchall(), columns=cols)

    for file in files:
        target = out or ROOT / "outputs" / file.parent.name
        target.mkdir(parents=True, exist_ok=True)
        for name, sql in split_queries(file.read_text(encoding="utf-8")):
            frame = execute(sql)
            for col in frame.columns:  # Decimal -> float for clean CSVs
                if frame[col].dtype == object and len(frame) and type(frame[col].dropna().iloc[0]).__name__ == "Decimal":
                    frame[col] = frame[col].astype(float)
            frame.to_csv(target / f"{name}.csv", index=False)
            results[name] = frame
            if not quiet:
                print(f"\n== {file.name} :: {name} ({len(frame)} rows)")
                print(frame.head(25).to_string(index=False))
    con.close()
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--engine", choices=["postgres", "duckdb"], default="postgres")
    parser.add_argument("--schema", default="public")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--quiet", action="store_true")
    a = parser.parse_args()
    run(a.paths, a.engine, a.schema, a.out, a.quiet)

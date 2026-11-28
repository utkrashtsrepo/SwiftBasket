"""Create the schema and load the generated (synthetic) historical data into PostgreSQL.

Usage:
    python -m analytics.load_data    # drop, recreate and load everything

Why this replaces the original psql \\copy script: the generator writes some ID
columns as floats (for example store_id "10.0") because they contain blanks.
PostgreSQL rejects "10.0" for a BIGINT column, so the original loader failed.
Here every ID column is cast to a nullable integer before COPY.
"""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd

from analytics.db import connect

ROOT = Path(__file__).resolve().parents[1]

# Load order respects foreign keys.
TABLES = [
    "users", "stores", "products", "sessions", "searches", "checkout_attempts",
    "payment_attempts", "orders", "order_items", "order_status_history",
    "experiment_assignments", "events",
]

SCHEMA_FILES = [
    ROOT / "sql/schema/01_create_schema.sql",
    ROOT / "sql/schema/10_app_extensions.sql",
]


def _clean(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    for col in frame.columns:
        if col.endswith("_id") or col in {"attempt_number", "result_count", "response_time_ms",
                                         "item_count", "quantity", "processing_time_ms",
                                         "estimated_delivery_minutes"}:
            if frame[col].dtype.kind == "f":
                frame[col] = frame[col].astype("Int64")
    return frame


def run_sql_file(cur, path: Path) -> None:
    cur.execute(path.read_text(encoding="utf-8"))


def load(folder: Path | None = None, url: str | None = None, quiet: bool = False) -> None:
    folder = Path(folder or ROOT / "data/generated")
    conn = connect(url)
    with conn, conn.cursor() as cur:
        cur.execute("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;")
        run_sql_file(cur, SCHEMA_FILES[0])
        for table in TABLES:
            path = folder / f"{table}.csv"
            frame = _clean(pd.read_csv(path))
            buffer = io.StringIO()
            frame.to_csv(buffer, index=False)
            buffer.seek(0)
            cols = ",".join(frame.columns)
            cur.copy_expert(f"COPY {table} ({cols}) FROM STDIN WITH CSV HEADER NULL ''", buffer)
            if not quiet:
                print(f"loaded {table:<24} {len(frame):>9,} rows")
        # App extensions run after the load so sequences start above the historical IDs.
        run_sql_file(cur, SCHEMA_FILES[1])
        cur.execute("ANALYZE")
    conn.close()
    if not quiet:
        print("done")


if __name__ == "__main__":
    load()

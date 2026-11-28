"""Test setup: build a small generated dataset and load it into a separate test database.

The test database name is the main database name + '_test'. It is dropped and rebuilt for
each test run, so tests never touch your real data.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import psycopg2
import pytest
from psycopg2.extensions import make_dsn, parse_dsn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analytics.db import db_url  # noqa: E402

BASE_URL = db_url()
TEST_DB = parse_dsn(BASE_URL).get("dbname", "swiftbasket") + "_test"
TEST_URL = make_dsn(BASE_URL, dbname=TEST_DB)
ADMIN_URL = make_dsn(BASE_URL, dbname="postgres")

os.environ["SWIFTBASKET_DB_URL"] = TEST_URL
os.environ["SWIFTBASKET_ALLOW_FAULTS"] = "1"


def _generate(folder: Path, users: int = 3000) -> None:
    from data.generator.config_loader import load_config
    from data.generator.dimensions import OUTPUT_COLUMNS, generate_products, generate_stores, validate_dimensions
    from data.generator.experiments import assign_experiment
    from data.generator.journeys import generate_activity
    from data.generator.users import generate_users

    config = load_config(ROOT / "config/generation_config.yaml")
    config["scale"]["users"] = users
    dim_rng, user_rng, exp_rng, journey_rng = [np.random.default_rng(x) for x in np.random.SeedSequence(7).spawn(4)]
    stores = generate_stores(config, dim_rng)
    products_full = generate_products(config, dim_rng)
    validate_dimensions(stores, products_full, config)
    products = products_full[OUTPUT_COLUMNS]
    user_frame, private = generate_users(config, user_rng)
    assignments = assign_experiment(user_frame, config, exp_rng)
    activity = generate_activity(user_frame, private, stores, products, assignments, config, journey_rng)
    frames = {"users": user_frame, "stores": stores, "products": products, **activity}
    folder.mkdir(parents=True, exist_ok=True)
    for name, frame in frames.items():
        frame.to_csv(folder / f"{name}.csv", index=False)


@pytest.fixture(scope="session")
def test_db(tmp_path_factory):
    conn = psycopg2.connect(ADMIN_URL)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        cur.execute(f"CREATE DATABASE {TEST_DB}")
    conn.close()
    folder = tmp_path_factory.mktemp("generated")
    _generate(folder)
    from analytics.load_data import load

    load(folder=folder, url=TEST_URL, quiet=True)
    return TEST_URL


@pytest.fixture(scope="session")
def client(test_db):
    from fastapi.testclient import TestClient

    from app.backend.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def admin_headers():
    return {"X-Admin-Token": os.environ.get("SWIFTBASKET_ADMIN_TOKEN", "local-admin")}

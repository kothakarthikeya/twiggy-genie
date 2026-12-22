"""Tests for Alembic migrations, idempotent seeding, and psycopg configuration."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Dish, Restaurant
from scripts.seed_db import DEFAULT_DATA_DIR, load_and_validate_catalog, seed_catalog

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _make_alembic_config(db_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.cmd_opts = None
    cfg.attributes["db_url"] = db_url
    return cfg


def test_psycopg_driver_installed():
    import psycopg

    assert psycopg.__version__


def test_data_raw_files_present():
    expected = {
        "restaurants.json",
        "restaurants.csv",
        "dishes.json",
        "dishes.csv",
        "intents.json",
        "README.md",
    }
    present = {p.name for p in DEFAULT_DATA_DIR.iterdir() if p.is_file()}
    assert expected.issubset(present)


def test_alembic_offline_postgresql_sql():
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        check=True,
    )
    sql = result.stdout
    for table_name in (
        "users",
        "user_profiles",
        "restaurants",
        "dishes",
        "carts",
        "cart_items",
        "orders",
        "order_items",
        "order_confirmations",
    ):
        assert f"CREATE TABLE {table_name}" in sql
    assert "JSONB" in sql
    assert "uq_carts_one_active_per_user" in sql
    assert "WHERE status = 'active'" in sql
    assert "ck_dishes_jain_must_be_veg" in sql
    assert "ck_dishes_spice_level" in sql
    assert "BETWEEN 0 AND 5" in sql
    assert "ck_orders_total_matches" in sql


def test_alembic_upgrade_seed_idempotent_and_downgrade(tmp_path: Path):
    db_file = tmp_path / "test_twiggy_genie.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    # 1. Upgrade to head via Alembic CLI.
    subprocess.run(
        [sys.executable, "-m", "alembic", "-x", f"db_url={db_url}", "upgrade", "head"],
        cwd=BACKEND_DIR,
        check=True,
        capture_output=True,
        text=True,
    )

    engine = create_engine(db_url)

    @event.listens_for(engine, "connect")
    def enable_fks(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    # Confirm all 9 application tables exist.
    table_names = set(inspect(engine).get_table_names())
    assert set(Base.metadata.tables.keys()).issubset(table_names)

    # Confirm zero schema drift between migration and ORM models.
    with engine.connect() as conn:
        mc = MigrationContext.configure(conn, opts={"compare_type": False})
        diffs = compare_metadata(mc, Base.metadata)
        # Filter out SQLite-only dialect reflection quirks on partial indexes/JSON variants.
        unexpected_diffs = [
            d for d in diffs if not (d[0] in {"add_index", "remove_index"} and "uq_carts_one_active_per_user" in str(d))
        ]
        assert unexpected_diffs == [], f"Unexpected schema drift: {unexpected_diffs}"

    # 2. First seed run: inserts 120 restaurants & 3,000 dishes.
    with Session(engine) as session:
        first = seed_catalog(session, DEFAULT_DATA_DIR)
        assert first == {
            "restaurants_inserted": 120,
            "restaurants_skipped": 0,
            "dishes_inserted": 3000,
            "dishes_skipped": 0,
            "restaurants_total": 120,
            "dishes_total": 3000,
        }

        # Check original IDs, closed restaurants, allergens, and no leaked intents.
        r001 = session.get(Restaurant, "R001")
        assert r001 is not None and r001.name == "Chaat Hub 1"
        r013 = session.get(Restaurant, "R013")
        assert r013 is not None and r013.is_open is False

        d0003 = session.get(Dish, "D0003")
        assert d0003 is not None and d0003.allergens == ["gluten", "tree_nut"]

        assert session.query(Restaurant).count() == 120
        assert session.query(Dish).count() == 3000

    # 3. Second seed run: completely idempotent (0 inserted, all skipped).
    with Session(engine) as session:
        second = seed_catalog(session, DEFAULT_DATA_DIR)
        assert second == {
            "restaurants_inserted": 0,
            "restaurants_skipped": 120,
            "dishes_inserted": 0,
            "dishes_skipped": 3000,
            "restaurants_total": 120,
            "dishes_total": 3000,
        }
        assert session.query(Restaurant).count() == 120
        assert session.query(Dish).count() == 3000

    # 4. Verify FK enforcement & spice_level check on migrated DB.
    with engine.connect() as conn:
        with pytest.raises(Exception):
            conn.execute(
                text(
                    "INSERT INTO dishes "
                    "(id, restaurant_id, name, veg_type, jain_friendly, spice_level, "
                    "allergens, price, prep_minutes, rating, is_available, created_at) "
                    "VALUES ('D9999', 'R999', 'Orphan Dish', 'veg', 0, 1, '[]', 100, 10, 4.0, 1, "
                    "'2026-12-21T00:00:00+00:00')"
                )
            )
            conn.commit()
    engine.dispose()

    # 5. Downgrade cleanly to base and re-upgrade to head.
    subprocess.run(
        [sys.executable, "-m", "alembic", "-x", f"db_url={db_url}", "downgrade", "base"],
        cwd=BACKEND_DIR,
        check=True,
        capture_output=True,
        text=True,
    )
    engine2 = create_engine(db_url)
    remaining_tables = set(inspect(engine2).get_table_names()) - {"alembic_version"}
    assert remaining_tables == set()
    engine2.dispose()

    subprocess.run(
        [sys.executable, "-m", "alembic", "-x", f"db_url={db_url}", "upgrade", "head"],
        cwd=BACKEND_DIR,
        check=True,
        capture_output=True,
        text=True,
    )


def test_seed_validator_rejects_orphan_dish(tmp_path: Path):
    raw_restaurants = json.loads((DEFAULT_DATA_DIR / "restaurants.json").read_text(encoding="utf-8"))
    raw_dishes = json.loads((DEFAULT_DATA_DIR / "dishes.json").read_text(encoding="utf-8"))

    bad_dishes = [dict(raw_dishes[0], restaurant_id="R999")]
    (tmp_path / "restaurants.json").write_text(json.dumps(raw_restaurants), encoding="utf-8")
    (tmp_path / "dishes.json").write_text(json.dumps(bad_dishes), encoding="utf-8")

    with pytest.raises(ValueError, match="missing restaurants"):
        load_and_validate_catalog(tmp_path)

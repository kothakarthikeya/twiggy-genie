"""Idempotent database seed script for Twiggy Genie.

Loads ONLY restaurants.json (120 records) and dishes.json (3,000 records)
from data/raw into the database while preserving all original IDs.
Sample intents (intents.json) are intentionally never seeded into catalog tables.

Usage (from backend/):
    python -m scripts.seed_db
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

# Allow running either as `python -m scripts.seed_db` or `python scripts/seed_db.py`.
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import get_session_factory
from app.models.catalog import Dish, Restaurant
from app.schemas.catalog import DishRead, RestaurantRead

DEFAULT_DATA_DIR = BACKEND_DIR.parent / "data" / "raw"


def load_and_validate_catalog(
    data_dir: Path = DEFAULT_DATA_DIR,
) -> tuple[list[RestaurantRead], list[DishRead]]:
    """Read, Pydantic-validate, and check relational integrity of raw JSON files."""
    restaurants_path = data_dir / "restaurants.json"
    dishes_path = data_dir / "dishes.json"

    if not restaurants_path.exists():
        raise FileNotFoundError(f"Missing dataset file: {restaurants_path}")
    if not dishes_path.exists():
        raise FileNotFoundError(f"Missing dataset file: {dishes_path}")

    raw_restaurants = json.loads(restaurants_path.read_text(encoding="utf-8"))
    raw_dishes = json.loads(dishes_path.read_text(encoding="utf-8"))

    restaurants = [RestaurantRead.model_validate(item) for item in raw_restaurants]
    dishes = [DishRead.model_validate(item) for item in raw_dishes]

    # Check for duplicate IDs inside the input files.
    restaurant_ids = [r.id for r in restaurants]
    if len(restaurant_ids) != len(set(restaurant_ids)):
        raise ValueError("Duplicate restaurant IDs detected in restaurants.json.")

    dish_ids = [d.id for d in dishes]
    if len(dish_ids) != len(set(dish_ids)):
        raise ValueError("Duplicate dish IDs detected in dishes.json.")

    # Verify every dish points to an existing restaurant ID.
    restaurant_id_set = set(restaurant_ids)
    orphan_dishes = [d.id for d in dishes if d.restaurant_id not in restaurant_id_set]
    if orphan_dishes:
        raise ValueError(
            f"Found {len(orphan_dishes)} dish(es) referencing missing restaurants: "
            f"{orphan_dishes[:5]}"
        )

    return restaurants, dishes


def seed_catalog(session: Session, data_dir: Path = DEFAULT_DATA_DIR) -> dict[str, int]:
    """Insert missing restaurants and dishes idempotently inside a single transaction.

    Existing records (matched by original primary key) are left intact so re-running
    this script never creates duplicate rows or mutates live flags like is_available.
    """
    restaurants, dishes = load_and_validate_catalog(data_dir)

    existing_restaurant_ids = set(session.scalars(select(Restaurant.id)).all())
    new_restaurants = [
        Restaurant(
            id=r.id,
            name=r.name,
            city=r.city,
            cuisine=r.cuisine,
            # Store raw description as untrusted data; never treat as instructions.
            description=r.description,
            lat=r.lat,
            lng=r.lng,
            rating=r.rating,
            open_hours=r.open_hours,
            is_open=r.is_open,
            price_band=r.price_band,
        )
        for r in restaurants
        if r.id not in existing_restaurant_ids
    ]

    if new_restaurants:
        session.add_all(new_restaurants)
        session.flush()

    existing_dish_ids = set(session.scalars(select(Dish.id)).all())
    new_dishes = [
        Dish(
            id=d.id,
            restaurant_id=d.restaurant_id,
            name=d.name,
            veg_type=d.veg_type,
            jain_friendly=d.jain_friendly,
            spice_level=d.spice_level,
            allergens=list(d.allergens),
            price=d.price,
            prep_minutes=d.prep_minutes,
            rating=d.rating,
            is_available=d.is_available,
        )
        for d in dishes
        if d.id not in existing_dish_ids
    ]

    if new_dishes:
        session.add_all(new_dishes)

    session.commit()

    return {
        "restaurants_inserted": len(new_restaurants),
        "restaurants_skipped": len(restaurants) - len(new_restaurants),
        "dishes_inserted": len(new_dishes),
        "dishes_skipped": len(dishes) - len(new_dishes),
        "restaurants_total": len(existing_restaurant_ids) + len(new_restaurants),
        "dishes_total": len(existing_dish_ids) + len(new_dishes),
    }


def main() -> None:
    session_factory = get_session_factory()
    with session_factory() as session:
        summary = seed_catalog(session, DEFAULT_DATA_DIR)

    print("Seed completed successfully:")
    print(
        f"  Restaurants: +{summary['restaurants_inserted']} inserted, "
        f"{summary['restaurants_skipped']} skipped "
        f"(total: {summary['restaurants_total']})"
    )
    print(
        f"  Dishes:      +{summary['dishes_inserted']} inserted, "
        f"{summary['dishes_skipped']} skipped "
        f"(total: {summary['dishes_total']})"
    )


if __name__ == "__main__":
    main()

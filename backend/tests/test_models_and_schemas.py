"""Basic validation tests for Twiggy Genie ORM models, schemas, and raw dataset."""

import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql

from app.database import Base, utcnow
from app.main import app
from app.models import (
    Cart,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    Restaurant,
    User,
    UserProfile,
)
from app.schemas.catalog import DishRead, RestaurantRead

# Prefer project data/raw if populated; fall back to workspace twiggy_genie_v1.
PROJECT_RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"
FALLBACK_RAW_DIR = Path(r"C:\Users\kotha\Downloads\project\twiggy_genie_v1")
RAW_DIR = PROJECT_RAW_DIR if (PROJECT_RAW_DIR / "restaurants.json").exists() else FALLBACK_RAW_DIR


@pytest.fixture()
def db_session() -> Session:
    """Create a fresh in-memory SQLite database with FK enforcement enabled."""
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def enable_sqlite_fks(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_health_endpoint():
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_all_nine_tables_compile_for_postgresql():
    expected_tables = {
        "users",
        "user_profiles",
        "restaurants",
        "dishes",
        "carts",
        "cart_items",
        "orders",
        "order_items",
        "order_confirmations",
    }
    assert set(Base.metadata.tables.keys()) == expected_tables

    pg_dialect = postgresql.dialect()
    for table in Base.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=pg_dialect))
        assert f"CREATE TABLE {table.name}" in ddl


def test_raw_dataset_validates_and_loads(db_session: Session):
    raw_restaurants = json.loads((RAW_DIR / "restaurants.json").read_text(encoding="utf-8"))
    raw_dishes = json.loads((RAW_DIR / "dishes.json").read_text(encoding="utf-8"))

    restaurants = [RestaurantRead.model_validate(r) for r in raw_restaurants]
    dishes = [DishRead.model_validate(d) for d in raw_dishes]

    assert len(restaurants) == 120
    assert len(dishes) == 3000

    db_session.add_all([Restaurant(**r.model_dump()) for r in restaurants])
    db_session.flush()
    db_session.add_all([Dish(**d.model_dump()) for d in dishes])
    db_session.commit()

    assert db_session.query(Restaurant).count() == 120
    assert db_session.query(Dish).count() == 3000
    assert db_session.get(Restaurant, "R001") is not None
    assert db_session.get(Dish, "D0001") is not None
    assert db_session.query(Dish).filter(Dish.spice_level == 0).count() == 430


def test_jain_dish_must_be_veg_constraint(db_session: Session):
    db_session.add(
        Restaurant(
            id="R001",
            name="Test",
            city="Bengaluru",
            cuisine="South Indian",
            description="Test desc",
            lat=12.97,
            lng=77.59,
            rating=Decimal("4.2"),
            open_hours="10:00-23:00",
            is_open=True,
            price_band=2,
        )
    )
    db_session.flush()
    db_session.add(
        Dish(
            id="D9999",
            restaurant_id="R001",
            name="Invalid Jain Chicken",
            veg_type="nonveg",
            jain_friendly=True,
            spice_level=2,
            allergens=[],
            price=250,
            prep_minutes=15,
            rating=Decimal("4.0"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_cart_order_and_confirmation_flow_constraints(db_session: Session):
    user = User(email="alice@example.com", full_name="Alice", password_hash="hashed-value")
    user.profile = UserProfile(diet="veg", allergens=["peanut"], city="Bengaluru")
    restaurant = Restaurant(
        id="R001",
        name="Chaat Hub 1",
        city="Bengaluru",
        cuisine="South Indian",
        description="Clean description.",
        lat=13.04,
        lng=77.61,
        rating=Decimal("4.7"),
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
    )
    dish = Dish(
        id="D0001",
        restaurant_id="R001",
        name="Mysore Masala Dosa",
        veg_type="veg",
        jain_friendly=False,
        spice_level=4,
        allergens=[],
        price=343,
        prep_minutes=10,
        rating=Decimal("4.1"),
    )
    db_session.add_all([user, restaurant, dish])
    db_session.flush()

    cart = Cart(user_id=user.id, restaurant_id="R001", status="active")
    db_session.add(cart)
    db_session.flush()
    db_session.add(CartItem(cart_id=cart.id, dish_id="D0001", quantity=2, unit_price=343))
    db_session.flush()

    # Duplicate active cart for same user must fail.
    db_session.add(Cart(user_id=user.id, restaurant_id="R001", status="active"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Re-seed clean valid order + confirmation check.
    user = User(email="bob@example.com", full_name="Bob", password_hash="hashed-value")
    db_session.add_all([user, restaurant, dish])
    db_session.flush()
    order = Order(
        user_id=user.id,
        restaurant_id="R001",
        status="pending_confirmation",
        delivery_address="12 MG Road, Bengaluru",
        subtotal_amount=686,
        delivery_fee=40,
        total_amount=726,
        estimated_minutes=25,
    )
    db_session.add(order)
    db_session.flush()
    db_session.add(
        OrderItem(
            order_id=order.id,
            dish_id="D0001",
            dish_name_snapshot="Mysore Masala Dosa",
            veg_type_snapshot="veg",
            unit_price_snapshot=343,
            quantity=2,
            line_total=686,
        )
    )
    db_session.add(
        OrderConfirmation(
            order_id=order.id,
            confirmation_token="tok_test_12345678",
            requires_extra_confirmation=False,
            status="pending",
            confirmed_amount=726,
            confirmed_address="12 MG Road, Bengaluru",
            expires_at=utcnow() + timedelta(minutes=15),
        )
    )
    db_session.commit()
    assert order.confirmation is not None
    assert order.confirmation.status == "pending"

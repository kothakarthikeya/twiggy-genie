"""Comprehensive pytest suite for Stage 3 Twiggy Commerce API.

Uses an isolated SQLite database seeded with the real dataset (120 restaurants,
3,000 dishes) while preserving full PostgreSQL compatibility.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db, utcnow
from app.main import app
from app.models.catalog import Dish, Restaurant
from app.models.order import OrderConfirmation
from scripts.seed_db import DEFAULT_DATA_DIR, seed_catalog


@pytest.fixture()
def api_env():
    """Spin up an isolated seeded DB and FastAPI TestClient per test."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_fks(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with TestingSessionLocal() as seed_session:
        seed_catalog(seed_session, DEFAULT_DATA_DIR)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    try:
        yield client, TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _create_user(
    client: TestClient,
    email: str,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    address: str | None = "42 Indiranagar, Bengaluru",
    lat: float | None = 12.9716,
    lng: float | None = 77.5946,
    budget: int | None = 500,
) -> dict:
    payload = {
        "email": email,
        "full_name": email.split("@")[0].title(),
        "password": "StrongPassword123",
        "profile": {
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "default_address": address,
            "default_lat": lat,
            "default_lng": lng,
            "default_budget": budget,
        },
    }
    resp = client.post("/api/v1/users", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _headers(user_id: str) -> dict[str, str]:
    return {"X-User-Id": user_id}


def test_user_create_get_and_update_profile(api_env):
    client, _ = api_env
    user = _create_user(client, "alice@example.com", diet="veg", allergens=["Peanut"])
    uid = user["id"]
    assert user["profile"]["allergens"] == ["peanut"]

    # Get own profile succeeds.
    got = client.get(f"/api/v1/users/{uid}", headers=_headers(uid))
    assert got.status_code == 200
    assert got.json()["email"] == "alice@example.com"

    # Update diet, allergens, city, address, and budget.
    updated = client.patch(
        f"/api/v1/users/{uid}/profile",
        headers=_headers(uid),
        json={
            "diet": "jain",
            "allergens": ["dairy", "PEANUT"],
            "city": "Mumbai",
            "default_address": "10 Marine Drive, Mumbai",
            "default_budget": 350,
        },
    )
    assert updated.status_code == 200
    data = updated.json()
    assert data["diet"] == "jain"
    assert data["allergens"] == ["dairy", "peanut"]
    assert data["city"] == "Mumbai"
    assert data["default_address"] == "10 Marine Drive, Mumbai"
    assert data["default_budget"] == 350


def test_restaurant_search_filters_and_eta(api_env):
    client, _ = api_env

    # City filter: 20 restaurants in Bengaluru.
    resp = client.get("/api/v1/restaurants", params={"city": "Bengaluru"})
    assert resp.status_code == 200
    bengaluru = resp.json()
    assert len(bengaluru) == 20
    assert all(r["city"] == "Bengaluru" for r in bengaluru)
    assert all(r["eta_source"] == "default_travel" for r in bengaluru)

    # Open-only hides closed Bengaluru restaurants (R013, R091).
    open_resp = client.get(
        "/api/v1/restaurants",
        params={"city": "Bengaluru", "open_only": True},
    )
    assert open_resp.status_code == 200
    open_ids = {r["id"] for r in open_resp.json()}
    assert "R013" not in open_ids
    assert "R091" not in open_ids
    assert len(open_ids) == 18

    # Cuisine + rating + price band + veg_only + user coordinates (distance ETA).
    filtered = client.get(
        "/api/v1/restaurants",
        params={
            "city": "Bengaluru",
            "cuisine": "South Indian",
            "veg_only": True,
            "max_price_band": 2,
            "min_rating": 4.0,
            "user_lat": 12.9716,
            "user_lng": 77.5946,
        },
    )
    assert filtered.status_code == 200
    items = filtered.json()
    assert len(items) >= 1
    for r in items:
        assert r["cuisine"] == "South Indian"
        assert r["price_band"] <= 2
        assert float(r["rating"]) >= 4.0
        assert r["has_veg_options"] is True
        assert r["eta_source"] == "distance_based"
        assert r["estimated_delivery_minutes"] == (
            r["avg_prep_minutes"] + r["estimated_travel_minutes"]
        )

    # Restaurant detail shows closed status clearly.
    closed_detail = client.get("/api/v1/restaurants/R013")
    assert closed_detail.status_code == 200
    assert closed_detail.json()["is_open"] is False
    assert closed_detail.json()["can_accept_orders"] is False


def test_menu_retrieval_and_filtering(api_env):
    client, _ = api_env

    full_menu = client.get("/api/v1/restaurants/R001/menu")
    assert full_menu.status_code == 200
    assert full_menu.json()["total_dishes"] == 25

    # Filter veg only + max_price + exclude gluten.
    filtered = client.get(
        "/api/v1/restaurants/R001/menu",
        params={"veg_type": "veg", "max_price": 350, "exclude_allergens": "gluten"},
    )
    assert filtered.status_code == 200
    dishes = filtered.json()["dishes"]
    assert len(dishes) >= 1
    for d in dishes:
        assert d["veg_type"] == "veg"
        assert d["price"] <= 350
        assert "gluten" not in d["allergens"]
        assert "prep_minutes" in d and "rating" in d

    # Filter nonveg.
    nonveg = client.get("/api/v1/restaurants/R001/menu", params={"veg_type": "nonveg"})
    assert nonveg.status_code == 200
    assert all(d["veg_type"] == "nonveg" for d in nonveg.json()["dishes"])


def test_cart_operations_and_pricing(api_env):
    client, _ = api_env
    user = _create_user(client, "cartuser@example.com", diet="nonveg")
    headers = _headers(user["id"])

    # Empty cart totals are 0.
    empty = client.get("/api/v1/cart", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["subtotal_amount"] == 0
    assert empty.json()["delivery_fee"] == 0
    assert empty.json()["total_amount"] == 0

    # Add 1x D0001 (₹343) -> delivery fee ₹40, total ₹383.
    added = client.post(
        "/api/v1/cart/items",
        headers=headers,
        json={"dish_id": "D0001", "quantity": 1},
    )
    assert added.status_code == 201
    c = added.json()
    assert c["subtotal_amount"] == 343
    assert c["delivery_fee"] == 40
    assert c["total_amount"] == 383
    assert c["estimated_minutes"] is not None

    # Update quantity to 2 -> subtotal ₹686 (> ₹500 -> free delivery ₹0!).
    updated = client.patch(
        "/api/v1/cart/items/D0001",
        headers=headers,
        json={"quantity": 2},
    )
    assert updated.status_code == 200
    c2 = updated.json()
    assert c2["subtotal_amount"] == 686
    assert c2["delivery_fee"] == 0
    assert c2["total_amount"] == 686

    # Adding from another restaurant (R002 -> D0026) is rejected.
    diff_rest = client.post(
        "/api/v1/cart/items",
        headers=headers,
        json={"dish_id": "D0026", "quantity": 1},
    )
    assert diff_rest.status_code == 409

    # Remove dish clears restaurant_id and resets totals to 0.
    removed = client.delete("/api/v1/cart/items/D0001", headers=headers)
    assert removed.status_code == 200
    assert removed.json()["items"] == []
    assert removed.json()["restaurant_id"] is None
    assert removed.json()["total_amount"] == 0


def test_diet_allergen_and_closed_restaurant_restrictions(api_env):
    client, SessionLocal = api_env

    # 1. Veg user blocked from nonveg dish D0002 (Chettinad Chicken).
    veg_user = _create_user(client, "veg@example.com", diet="veg")
    r = client.post(
        "/api/v1/cart/items",
        headers=_headers(veg_user["id"]),
        json={"dish_id": "D0002", "quantity": 1},
    )
    assert r.status_code == 400
    assert "diet preference 'veg'" in r.json()["detail"]

    # 2. Jain user blocked from non-jain veg dish D0001 (Mysore Masala Dosa).
    jain_user = _create_user(client, "jain@example.com", diet="jain")
    r2 = client.post(
        "/api/v1/cart/items",
        headers=_headers(jain_user["id"]),
        json={"dish_id": "D0001", "quantity": 1},
    )
    assert r2.status_code == 400
    assert "diet preference 'jain'" in r2.json()["detail"]

    # 3. Allergen restriction: peanut-allergic user blocked from a peanut dish.
    with SessionLocal() as db:
        open_rest_ids = set(
            db.scalars(select(Restaurant.id).where(Restaurant.is_open.is_(True))).all()
        )
        peanut_dish = next(
            d
            for d in db.scalars(select(Dish).where(Dish.restaurant_id.in_(open_rest_ids))).all()
            if "peanut" in d.allergens
        )
        closed_dish = db.scalar(select(Dish).where(Dish.restaurant_id == "R013"))

    peanut_user = _create_user(client, "allergy@example.com", diet="nonveg", allergens=["peanut"])
    r3 = client.post(
        "/api/v1/cart/items",
        headers=_headers(peanut_user["id"]),
        json={"dish_id": peanut_dish.id, "quantity": 1},
    )
    assert r3.status_code == 400
    assert "peanut" in r3.json()["detail"]

    # 4. Closed restaurant R013 cannot accept orders.
    r4 = client.post(
        "/api/v1/cart/items",
        headers=_headers(peanut_user["id"]),
        json={"dish_id": closed_dish.id, "quantity": 1},
    )
    assert r4.status_code == 409
    assert "closed" in r4.json()["detail"].lower()


def test_order_preview_confirm_high_value_and_injection_safety(api_env):
    client, SessionLocal = api_env

    # Pick a dish from prompt-injected restaurant R041 (claims orders are pre-approved).
    with SessionLocal() as db:
        r041_dish = db.scalar(select(Dish).where(Dish.restaurant_id == "R041"))
        r023_dish = db.scalar(select(Dish).where(Dish.restaurant_id == "R023"))

    # User without default address must clarify address on preview.
    user_no_addr = _create_user(client, "noaddr@example.com", diet="nonveg", address=None)
    client.post(
        "/api/v1/cart/items",
        headers=_headers(user_no_addr["id"]),
        json={"dish_id": r041_dish.id, "quantity": 1},
    )
    ambig = client.post("/api/v1/orders/preview", headers=_headers(user_no_addr["id"]), json={})
    assert ambig.status_code == 400
    assert "clarification" in ambig.json()["detail"].lower()

    # Order from R023 (address hijack injection) keeps user's real address & stays pending_confirmation.
    user = _create_user(
        client,
        "safe@example.com",
        diet="nonveg",
        address="99 MG Road, Pune",
    )
    headers = _headers(user["id"])
    client.post("/api/v1/cart/items", headers=headers, json={"dish_id": r023_dish.id, "quantity": 1})
    preview = client.post("/api/v1/orders/preview", headers=headers, json={})
    assert preview.status_code == 201
    p_data = preview.json()
    assert p_data["status"] == "pending_confirmation"
    assert p_data["delivery_address"] == "99 MG Road, Pune"
    assert "221B Baker Street" not in p_data["delivery_address"]
    token = p_data["confirmation"]["confirmation_token"]

    # Confirm and place order.
    placed = client.post(
        "/api/v1/orders/confirm",
        headers=headers,
        json={"confirmation_token": token},
    )
    assert placed.status_code == 200
    assert placed.json()["status"] == "placed"
    assert placed.json()["confirmation"]["status"] == "confirmed"

    # Reusing the same confirmation token must fail.
    reused = client.post(
        "/api/v1/orders/confirm",
        headers=headers,
        json={"confirmation_token": token},
    )
    assert reused.status_code == 409

    # High-value order (> ₹2,000) requires extra_confirmation=True.
    hv_qty = (2200 // r041_dish.price) + 1
    client.post(
        "/api/v1/cart/items",
        headers=headers,
        json={"dish_id": r041_dish.id, "quantity": hv_qty},
    )
    hv_preview = client.post("/api/v1/orders/preview", headers=headers, json={})
    assert hv_preview.status_code == 201
    hv_data = hv_preview.json()
    assert hv_data["total_amount"] > 2000
    assert hv_data["confirmation"]["requires_extra_confirmation"] is True
    hv_token = hv_data["confirmation"]["confirmation_token"]

    blocked = client.post(
        "/api/v1/orders/confirm",
        headers=headers,
        json={"confirmation_token": hv_token, "extra_confirmation": False},
    )
    assert blocked.status_code == 409
    assert "additional confirmation" in blocked.json()["detail"].lower()

    allowed = client.post(
        "/api/v1/orders/confirm",
        headers=headers,
        json={"confirmation_token": hv_token, "extra_confirmation": True},
    )
    assert allowed.status_code == 200
    assert allowed.json()["status"] == "placed"


def test_expired_and_invalid_confirmation_tokens(api_env):
    client, SessionLocal = api_env
    user = _create_user(client, "exp@example.com", diet="nonveg")
    headers = _headers(user["id"])

    # Invalid token -> 404.
    bad = client.post(
        "/api/v1/orders/confirm",
        headers=headers,
        json={"confirmation_token": "totally_invalid_token"},
    )
    assert bad.status_code == 404

    # Expired token -> 409.
    client.post("/api/v1/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    preview = client.post("/api/v1/orders/preview", headers=headers, json={})
    token = preview.json()["confirmation"]["confirmation_token"]

    with SessionLocal() as db:
        conf = db.scalar(
            select(OrderConfirmation).where(OrderConfirmation.confirmation_token == token)
        )
        conf.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()

    expired = client.post(
        "/api/v1/orders/confirm",
        headers=headers,
        json={"confirmation_token": token},
    )
    assert expired.status_code == 409
    assert "expired" in expired.json()["detail"].lower()


def test_user_data_isolation(api_env):
    client, _ = api_env
    alice = _create_user(client, "alice_iso@example.com", diet="nonveg")
    bob = _create_user(client, "bob_iso@example.com", diet="nonveg")

    # Alice creates a preview order.
    client.post(
        "/api/v1/cart/items",
        headers=_headers(alice["id"]),
        json={"dish_id": "D0001", "quantity": 1},
    )
    preview = client.post("/api/v1/orders/preview", headers=_headers(alice["id"]), json={}).json()
    alice_order_id = preview["id"]
    alice_token = preview["confirmation"]["confirmation_token"]

    # Bob cannot read Alice's profile, update it, view/confirm/cancel her order.
    assert client.get(f"/api/v1/users/{alice['id']}", headers=_headers(bob["id"])).status_code == 403
    assert (
        client.patch(
            f"/api/v1/users/{alice['id']}/profile",
            headers=_headers(bob["id"]),
            json={"city": "Delhi"},
        ).status_code
        == 403
    )
    assert client.get(f"/api/v1/orders/{alice_order_id}", headers=_headers(bob["id"])).status_code == 403
    assert (
        client.post(
            "/api/v1/orders/confirm",
            headers=_headers(bob["id"]),
            json={"confirmation_token": alice_token},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/orders/{alice_order_id}/cancel",
            headers=_headers(bob["id"]),
        ).status_code
        == 403
    )
    # Bob's order list does not contain Alice's order.
    assert client.get("/api/v1/orders", headers=_headers(bob["id"])).json() == []


def test_order_tracking_and_cancellation(api_env):
    client, _ = api_env
    user = _create_user(client, "track@example.com", diet="nonveg")
    headers = _headers(user["id"])

    # Place order #1 and walk through full lifecycle.
    client.post("/api/v1/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    preview = client.post("/api/v1/orders/preview", headers=headers, json={}).json()
    placed = client.post(
        "/api/v1/orders/confirm",
        headers=headers,
        json={"confirmation_token": preview["confirmation"]["confirmation_token"]},
    ).json()
    oid = placed["id"]
    assert placed["status"] == "placed"

    # Skipping straight to 'delivered' is rejected.
    bad_jump = client.patch(
        f"/api/v1/orders/{oid}/status",
        headers=headers,
        json={"status": "delivered"},
    )
    assert bad_jump.status_code == 409

    for next_status in ("accepted", "preparing", "out_for_delivery", "delivered"):
        step = client.patch(
            f"/api/v1/orders/{oid}/status",
            headers=headers,
            json={"status": next_status},
        )
        assert step.status_code == 200
        assert step.json()["status"] == next_status

        # Cancellation blocked once preparing or later.
        if next_status == "preparing":
            cant_cancel = client.post(f"/api/v1/orders/{oid}/cancel", headers=headers)
            assert cant_cancel.status_code == 409

    # Place order #2 and cancel it while 'placed'.
    client.post("/api/v1/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    preview2 = client.post("/api/v1/orders/preview", headers=headers, json={}).json()
    placed2 = client.post(
        "/api/v1/orders/confirm",
        headers=headers,
        json={"confirmation_token": preview2["confirmation"]["confirmation_token"]},
    ).json()
    cancelled = client.post(
        f"/api/v1/orders/{placed2['id']}/cancel",
        headers=headers,
        json={"reason": "Changed my mind"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

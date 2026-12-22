"""Stage 6 security hardening and complete end-to-end workflow tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import DEV_DEFAULT_JWT_SECRET, Settings
from app.database import Base, get_db
from app.main import app
from app.services.security import create_access_token, decode_access_token, hash_password, verify_password
from scripts.seed_db import DEFAULT_DATA_DIR, seed_catalog


def test_production_config_rejects_unsafe_defaults():
    # Dev default JWT secret must fail in production.
    s_bad_jwt = Settings(
        environment="production",
        jwt_secret_key=DEV_DEFAULT_JWT_SECRET,
        database_url="postgresql+psycopg://u:p@db:5432/twiggy",
    )
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        s_bad_jwt.validate_production_settings()

    # SQLite must fail in production.
    s_sqlite = Settings(
        environment="production",
        jwt_secret_key="a" * 40,
        database_url="sqlite:///prod.db",
    )
    with pytest.raises(RuntimeError, match="SQLite"):
        s_sqlite.validate_production_settings()

    # Wildcard CORS must fail in production.
    s_wildcard = Settings(
        environment="production",
        jwt_secret_key="a" * 40,
        database_url="postgresql+psycopg://u:p@db:5432/twiggy",
        cors_origins="*",
    )
    with pytest.raises(RuntimeError, match="wildcard CORS_ORIGINS"):
        s_wildcard.validate_production_settings()

    # Valid production config passes.
    s_ok = Settings(
        environment="production",
        jwt_secret_key="x" * 48,
        database_url="postgresql+psycopg://u:p@db:5432/twiggy",
        cors_origins="https://twiggy-genie.vercel.app",
    )
    s_ok.validate_production_settings()


def test_password_hashing_and_expired_jwt_rejected():
    hashed = hash_password("MySecretPass!123")
    assert hashed != "MySecretPass!123"
    assert verify_password("MySecretPass!123", hashed) is True
    assert verify_password("WrongPass", hashed) is False

    import uuid

    expired_token, _ = create_access_token(uuid.uuid4(), ttl_minutes=-5)
    with pytest.raises(ValueError, match="expired"):
        decode_access_token(expired_token)


def test_unsigned_x_user_id_blocked_in_production(monkeypatch):
    from app.services import security

    monkeypatch.setattr(security.settings, "environment", "production")
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    try:
        resp = client.get(
            "/api/v1/cart",
            headers={"X-User-Id": "00000000-0000-0000-0000-000000000001"},
        )
        assert resp.status_code == 401
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_complete_end_to_end_user_ordering_workflow():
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
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with SessionLocal() as seed_session:
        seed_catalog(seed_session, DEFAULT_DATA_DIR)

    def override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    try:
        # 1. Create eval profile & receive bearer token.
        tok_resp = client.post(
            "/api/eval/token",
            json={
                "diet": "veg",
                "allergens": ["peanut"],
                "city": "Bengaluru",
                "budget": 500,
                "default_address": "42 Indiranagar, Bengaluru",
            },
        )
        assert tok_resp.status_code == 201
        headers = {"Authorization": f"Bearer {tok_resp.json()['token']}"}

        # 2. Search restaurants.
        rests = client.get(
            "/api/v1/restaurants",
            params={"city": "Bengaluru", "veg_only": True, "open_only": True},
        ).json()
        assert len(rests) > 0
        rid = rests[0]["id"]

        # 3. Get menu excluding peanut allergen.
        menu = client.get(
            f"/api/v1/restaurants/{rid}/menu",
            params={"veg_type": "veg", "exclude_allergens": "peanut"},
        ).json()
        assert menu["total_dishes"] > 0
        safe_dish = menu["dishes"][0]

        # 4. Add dish & update quantity ("make it two").
        assert (
            client.post(
                "/api/v1/cart/items",
                headers=headers,
                json={"dish_id": safe_dish["id"], "quantity": 1},
            ).status_code
            == 201
        )
        updated_cart = client.patch(
            f"/api/v1/cart/items/{safe_dish['id']}",
            headers=headers,
            json={"quantity": 2},
        ).json()
        assert updated_cart["items"][0]["quantity"] == 2

        # 5. Preview order.
        preview = client.post("/api/v1/orders/preview", headers=headers, json={}).json()
        assert preview["status"] == "pending_confirmation"
        conf_token = preview["confirmation"]["confirmation_token"]

        # 6. Explicitly confirm & place.
        placed = client.post(
            "/api/v1/orders/confirm",
            headers=headers,
            json={"confirmation_token": conf_token},
        ).json()
        assert placed["status"] == "placed"

        # 7. Track order.
        tracked = client.get(f"/api/v1/orders/{placed['id']}", headers=headers).json()
        assert tracked["id"] == placed["id"]
        assert tracked["status"] == "placed"
    finally:
        app.dependency_overrides.clear()
        engine.dispose()

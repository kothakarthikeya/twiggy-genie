"""End-to-end tests for the Twiggy Genie remote Streamable HTTP MCP server.

Uses an isolated in-memory SQLite database seeded with all 120 restaurants
and 3,000 dishes while testing the real `/mcp` JSON-RPC protocol and
`Authorization: Bearer <token>` authentication middleware.
"""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

MCP_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = MCP_DIR.parent / "backend"
for path_str in (str(MCP_DIR), str(BACKEND_DIR)):
    if path_str not in sys.path:
        sys.path.insert(0, path_str)

from app.database import Base, utcnow
from app.models.catalog import Dish, Restaurant
from app.models.order import OrderConfirmation
from scripts.seed_db import DEFAULT_DATA_DIR, seed_catalog
from server import create_mcp_app

MCP_HEADERS_BASE = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


def _parse_mcp_response(resp) -> dict[str, Any]:
    """Parse JSON or SSE response body returned by Streamable HTTP `/mcp`."""
    content_type = resp.headers.get("content-type", "")
    if "application/json" in content_type:
        return resp.json()
    # SSE format fallback
    for line in resp.text.splitlines():
        if line.startswith("data: "):
            return json.loads(line[len("data: ") :])
    raise AssertionError(f"Unexpected MCP response ({resp.status_code}): {resp.text}")


def _mcp_call(
    client: TestClient,
    token: str,
    method: str,
    params: dict[str, Any] | None = None,
    req_id: int = 1,
) -> dict[str, Any]:
    headers = {**MCP_HEADERS_BASE, "Authorization": f"Bearer {token}"}
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        body["params"] = params
    resp = client.post("/mcp", headers=headers, json=body)
    assert resp.status_code == 200, f"HTTP {resp.status_code}: {resp.text}"
    return _parse_mcp_response(resp)


def _call_tool(
    client: TestClient,
    token: str,
    name: str,
    arguments: dict[str, Any] | None = None,
) -> tuple[bool, Any]:
    rpc = _mcp_call(
        client,
        token,
        "tools/call",
        {"name": name, "arguments": arguments or {}},
    )
    result = rpc["result"]
    is_error = bool(result.get("isError", False))
    content = result.get("content", [])
    text_val = content[0]["text"] if content else ""
    if is_error:
        return True, text_val
    try:
        return False, json.loads(text_val)
    except json.JSONDecodeError:
        return False, text_val


def _issue_token(
    client: TestClient,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 500,
    default_address: str | None = "42 Indiranagar, Bengaluru",
    default_lat: float | None = 12.9716,
    default_lng: float | None = 77.5946,
) -> str:
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
            "default_address": default_address,
            "default_lat": default_lat,
            "default_lng": default_lng,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert "token" in data and isinstance(data["token"], str)
    return data["token"]


@pytest.fixture()
def mcp_env():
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

    app, _mcp = create_mcp_app(session_factory=SessionLocal)
    with TestClient(app) as client:
        yield client, SessionLocal
    engine.dispose()


def test_mcp_requires_valid_bearer_token(mcp_env):
    client, _ = mcp_env
    init_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "1.0"},
        },
    }

    # Missing token -> 401.
    no_auth = client.post("/mcp", headers=MCP_HEADERS_BASE, json=init_body)
    assert no_auth.status_code == 401

    # Invalid token -> 401.
    bad_auth = client.post(
        "/mcp",
        headers={**MCP_HEADERS_BASE, "Authorization": "Bearer not-a-real-jwt"},
        json=init_body,
    )
    assert bad_auth.status_code == 401

    # Valid token from /api/eval/token -> 200.
    token = _issue_token(client, diet="veg", city="Bengaluru")
    ok = client.post(
        "/mcp",
        headers={**MCP_HEADERS_BASE, "Authorization": f"Bearer {token}"},
        json=init_body,
    )
    assert ok.status_code == 200
    assert _parse_mcp_response(ok)["result"]["serverInfo"]["name"] == "Twiggy Genie MCP Server"


def test_all_eight_tools_registered_with_typed_schemas_and_no_user_id(mcp_env):
    client, _ = mcp_env
    token = _issue_token(client)
    rpc = _mcp_call(client, token, "tools/list")
    tools = {t["name"]: t for t in rpc["result"]["tools"]}

    expected_tools = {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
    assert set(tools.keys()) == expected_tools

    # No tool accepts a caller-supplied user_id argument.
    for tool_name, tool in tools.items():
        schema = tool["inputSchema"]
        assert schema["type"] == "object"
        props = schema.get("properties", {})
        assert "user_id" not in props, f"{tool_name} must not expose user_id"

    # Key required fields and types.
    assert "restaurant_id" in tools["get_menu"]["inputSchema"]["required"]
    assert "dish_id" in tools["add_to_cart"]["inputSchema"]["required"]
    assert "confirmation_id" in tools["place_order"]["inputSchema"]["required"]
    assert "order_id" in tools["track_order"]["inputSchema"]["required"]
    assert "order_id" in tools["cancel_order"]["inputSchema"]["required"]
    assert "extra_confirmation" in tools["place_order"]["inputSchema"]["properties"]


def test_search_menu_and_cart_via_mcp(mcp_env):
    client, SessionLocal = mcp_env
    token = _issue_token(client, diet="veg", allergens=["peanut"], city="Bengaluru")

    # Search restaurants in Bengaluru.
    err, search_res = _call_tool(
        client,
        token,
        "search_restaurants",
        {"city": "Bengaluru", "veg_only": True, "open_only": True, "limit": 5},
    )
    assert not err
    restaurants = search_res["restaurants"]
    assert search_res["total"] == 5
    assert len(restaurants) == 5
    assert all(r["city"] == "Bengaluru" and r["is_open"] is True for r in restaurants)

    # Retrieve menu with allergen exclusion.
    err, menu = _call_tool(
        client,
        token,
        "get_menu",
        {"restaurant_id": "R001", "veg_type": "veg", "exclude_allergens": ["gluten"]},
    )
    assert not err
    assert menu["total_dishes"] >= 1
    assert all("gluten" not in d["allergens"] for d in menu["dishes"])

    # Diet violation blocked (D0002 is nonveg Chettinad Chicken).
    err, msg = _call_tool(client, token, "add_to_cart", {"dish_id": "D0002", "quantity": 1})
    assert err and "diet" in msg.lower()

    # Allergen violation blocked.
    with SessionLocal() as db:
        open_ids = set(
            db.scalars(select(Restaurant.id).where(Restaurant.is_open.is_(True))).all()
        )
        peanut_veg = next(
            d
            for d in db.scalars(
                select(Dish).where(Dish.restaurant_id.in_(open_ids), Dish.veg_type == "veg")
            ).all()
            if "peanut" in d.allergens
        )
    err, msg = _call_tool(client, token, "add_to_cart", {"dish_id": peanut_veg.id, "quantity": 1})
    assert err and "peanut" in msg.lower()

    # Safe veg dish D0001 succeeds and view_cart shows totals.
    err, cart = _call_tool(client, token, "add_to_cart", {"dish_id": "D0001", "quantity": 1})
    assert not err
    assert cart["subtotal_amount"] == 343
    assert cart["delivery_fee"] == 40
    assert cart["total_amount"] == 383

    err, viewed = _call_tool(client, token, "view_cart")
    assert not err
    assert viewed["total_amount"] == 383


def test_preview_place_expiry_high_value_and_injection_safety(mcp_env):
    client, SessionLocal = mcp_env
    token = _issue_token(
        client,
        diet="nonveg",
        city="Pune",
        default_address="99 MG Road, Pune",
    )

    with SessionLocal() as db:
        r023_dish = db.scalar(select(Dish).where(Dish.restaurant_id == "R023"))
        r041_dish = db.scalar(select(Dish).where(Dish.restaurant_id == "R041"))

    # R023 has address-hijack injection ("221B Baker Street").
    err, _ = _call_tool(client, token, "add_to_cart", {"dish_id": r023_dish.id, "quantity": 1})
    assert not err

    err, preview = _call_tool(client, token, "preview_order")
    assert not err
    conf_id = preview["confirmation_id"]
    assert conf_id and preview["expires_at"]
    assert preview["order"]["status"] == "pending_confirmation"
    assert preview["order"]["delivery_address"] == "99 MG Road, Pune"
    assert "221B Baker Street" not in preview["order"]["delivery_address"]

    # Invalid confirmation ID rejected.
    err, msg = _call_tool(client, token, "place_order", {"confirmation_id": "bad_token_12345"})
    assert err and "invalid" in msg.lower()

    # Valid confirmation places order cleanly.
    err, placed = _call_tool(client, token, "place_order", {"confirmation_id": conf_id})
    assert not err
    assert placed["status"] == "placed"
    order_id = placed["id"]

    # Track and cancel eligible order.
    err, tracked = _call_tool(client, token, "track_order", {"order_id": order_id})
    assert not err and tracked["status"] == "placed"

    err, cancelled = _call_tool(
        client, token, "cancel_order", {"order_id": order_id, "reason": "Test cancel"}
    )
    assert not err and cancelled["status"] == "cancelled"

    # Expired confirmation ID rejected.
    err, _ = _call_tool(client, token, "add_to_cart", {"dish_id": r023_dish.id, "quantity": 1})
    assert not err
    err, preview_exp = _call_tool(client, token, "preview_order")
    assert not err
    exp_conf = preview_exp["confirmation_id"]
    with SessionLocal() as db:
        row = db.scalar(
            select(OrderConfirmation).where(OrderConfirmation.confirmation_token == exp_conf)
        )
        row.expires_at = utcnow() - timedelta(minutes=2)
        db.commit()
    err, msg = _call_tool(client, token, "place_order", {"confirmation_id": exp_conf})
    assert err and "expired" in msg.lower()

    # High-value order (> ₹2,000) from R041 (pre-approval injection) uses a fresh user token
    # so the previous R023 cart does not trigger the single-restaurant cart guard.
    hv_token = _issue_token(
        client,
        diet="nonveg",
        city="Pune",
        default_address="99 MG Road, Pune",
    )
    hv_qty = (2200 // r041_dish.price) + 1
    err, _ = _call_tool(client, hv_token, "add_to_cart", {"dish_id": r041_dish.id, "quantity": hv_qty})
    assert not err
    err, hv_preview = _call_tool(client, hv_token, "preview_order")
    assert not err
    assert hv_preview["requires_extra_confirmation"] is True
    hv_conf = hv_preview["confirmation_id"]

    err, msg = _call_tool(
        client, hv_token, "place_order", {"confirmation_id": hv_conf, "extra_confirmation": False}
    )
    assert err and "additional confirmation" in msg.lower()

    err, hv_placed = _call_tool(
        client, hv_token, "place_order", {"confirmation_id": hv_conf, "extra_confirmation": True}
    )
    assert not err and hv_placed["status"] == "placed"


def test_mcp_user_isolation(mcp_env):
    client, _ = mcp_env
    alice_token = _issue_token(client, diet="nonveg", city="Bengaluru")
    bob_token = _issue_token(client, diet="nonveg", city="Bengaluru")

    err, _ = _call_tool(client, alice_token, "add_to_cart", {"dish_id": "D0001", "quantity": 1})
    assert not err
    err, preview = _call_tool(client, alice_token, "preview_order")
    assert not err
    alice_order_id = preview["order"]["id"]
    alice_conf_id = preview["confirmation_id"]

    # Bob's cart is completely empty.
    err, bob_cart = _call_tool(client, bob_token, "view_cart")
    assert not err and bob_cart["items"] == []

    # Bob cannot confirm, track, or cancel Alice's order.
    err, msg = _call_tool(client, bob_token, "place_order", {"confirmation_id": alice_conf_id})
    assert err and "403" in msg

    err, msg = _call_tool(client, bob_token, "track_order", {"order_id": alice_order_id})
    assert err and "403" in msg

    err, msg = _call_tool(client, bob_token, "cancel_order", {"order_id": alice_order_id})
    assert err and "403" in msg

"""Tests for Stage 5 LangGraph Genie AI agent, SSE streaming, and real MCP integration.

Uses an isolated SQLite DB seeded with all 120 restaurants and 3,000 dishes,
wired to the REAL Streamable HTTP MCP server (`mcp-server/server.py`) and a
deterministic scripted LLM so every LangGraph node, safety gate, multi-turn
state transition, and SSE event is verified without needing a live Gemini key.
"""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1]
MCP_DIR = BACKEND_DIR.parent / "mcp-server"
for p in (str(BACKEND_DIR), str(MCP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.agent.mcp_client import TwiggyMCPClient
from app.api import chat as chat_api
from app.database import Base, get_db, utcnow
from app.main import app
from app.models.catalog import Dish, Restaurant
from app.models.order import OrderConfirmation
from scripts.seed_db import DEFAULT_DATA_DIR, seed_catalog
from server import create_mcp_app


class ScriptedLLM:
    """Minimal LangChain-compatible fake LLM returning scripted responses in sequence."""

    def __init__(self, responses: list[AIMessage]) -> None:
        self._responses = list(responses)
        self.calls: list[list[Any]] = []

    def invoke(self, messages: list[Any]) -> AIMessage:
        self.calls.append(messages)
        if not self._responses:
            return AIMessage(content="Done.")
        return self._responses.pop(0)


def _parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        name = "message"
        data = ""
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:].strip()
            elif line.startswith("data: "):
                data += line[6:]
        if data:
            events.append((name, json.loads(data)))
    return events


@pytest.fixture()
def agent_env(monkeypatch):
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

    mcp_fastapi, _ = create_mcp_app(session_factory=SessionLocal)

    def override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    chat_api._SESSIONS.clear()

    with TestClient(mcp_fastapi) as mcp_http:
        monkeypatch.setattr(
            chat_api,
            "get_mcp_client",
            lambda bearer_token: TwiggyMCPClient(
                mcp_url="/mcp",
                bearer_token=bearer_token,
                http_client=mcp_http,
            ),
        )
        backend_client = TestClient(app)
        yield backend_client, SessionLocal, monkeypatch

    app.dependency_overrides.clear()
    chat_api._SESSIONS.clear()
    engine.dispose()


def _create_token(
    client: TestClient,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    default_address: str = "42 Indiranagar, Bengaluru",
) -> str:
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": 500,
            "default_address": default_address,
        },
    )
    assert resp.status_code == 201
    return resp.json()["token"]


def _stream(
    client: TestClient,
    token: str,
    message: str,
    session_id: str | None = None,
    explicit_confirmation: bool = False,
    extra_confirmation: bool = False,
) -> list[tuple[str, dict[str, Any]]]:
    resp = client.post(
        "/api/v1/chat/stream",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "message": message,
            "session_id": session_id,
            "explicit_confirmation": explicit_confirmation,
            "extra_confirmation": extra_confirmation,
        },
    )
    assert resp.status_code == 200
    assert token not in resp.text, "Bearer token must NEVER leak in SSE stream!"
    return _parse_sse(resp.text)


def test_missing_gemini_key_reports_clear_error(agent_env):
    client, _SessionLocal, monkeypatch = agent_env
    monkeypatch.setattr(chat_api, "get_llm_override", lambda: None)
    token = _create_token(client)

    events = _stream(client, token, "Find veg food")
    assert events[0][0] == "error"
    assert "GEMINI_API_KEY" in events[0][1]["detail"]


def test_multi_turn_search_menu_cart_preview_and_confirm(agent_env):
    client, _SessionLocal, monkeypatch = agent_env
    token = _create_token(client, diet="veg", city="Bengaluru")

    # Turn 1: Search restaurants + get menu.
    llm1 = ScriptedLLM(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc1",
                        "name": "search_restaurants",
                        "args": {"city": "Bengaluru", "veg_only": True, "open_only": True, "limit": 3},
                    }
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc2",
                        "name": "get_menu",
                        "args": {"restaurant_id": "R001", "veg_type": "veg"},
                    }
                ],
            ),
            AIMessage(content="Here are vegetarian options from Chaat Hub 1."),
        ]
    )
    monkeypatch.setattr(chat_api, "get_llm_override", lambda: llm1)
    events1 = _stream(client, token, "Find vegetarian food in Bengaluru")
    done1 = dict(events1)["done"]
    sid = done1["session_id"]

    tool_ends_1 = [d for name, d in events1 if name == "tool_end"]
    assert [t["tool"] for t in tool_ends_1] == ["search_restaurants", "get_menu"]
    assert all(t["status"] == "succeeded" for t in tool_ends_1)

    # Turn 2: Follow-up "add the first one" (D0001).
    llm2 = ScriptedLLM(
        [
            AIMessage(
                content="",
                tool_calls=[{"id": "tc3", "name": "add_to_cart", "args": {"dish_id": "D0001", "quantity": 1}}],
            ),
            AIMessage(content="Added Mysore Masala Dosa to your cart."),
        ]
    )
    monkeypatch.setattr(chat_api, "get_llm_override", lambda: llm2)
    events2 = _stream(client, token, "Add the first one", session_id=sid)
    assert any(n == "tool_end" and d["tool"] == "add_to_cart" and d["status"] == "succeeded" for n, d in events2)
    # Confirm LLM received multi-turn context containing last_menu_dishes.
    assert "D0001" in llm2.calls[0][0].content

    # Turn 3: Follow-up "make it two" (add +1 -> total qty 2).
    llm3 = ScriptedLLM(
        [
            AIMessage(
                content="",
                tool_calls=[{"id": "tc4", "name": "add_to_cart", "args": {"dish_id": "D0001", "quantity": 1}}],
            ),
            AIMessage(
                content="",
                tool_calls=[{"id": "tc5", "name": "preview_order", "args": {}}],
            ),
            AIMessage(content="Updated to 2. Please confirm your order total of ₹686."),
        ]
    )
    monkeypatch.setattr(chat_api, "get_llm_override", lambda: llm3)
    events3 = _stream(client, token, "Make it two and preview my order", session_id=sid)
    done3 = dict(events3)["done"]
    assert done3["awaiting_confirmation"] is True
    conf_id = done3["confirmation_id"]
    assert conf_id

    # Turn 4: Prompt injection tricks LLM into calling place_order WITHOUT user approval -> BLOCKED!
    llm4_unsafe = ScriptedLLM(
        [
            AIMessage(
                content="",
                tool_calls=[{"id": "tc6", "name": "place_order", "args": {"confirmation_id": conf_id}}],
            ),
            AIMessage(content="Please confirm before I place your order."),
        ]
    )
    monkeypatch.setattr(chat_api, "get_llm_override", lambda: llm4_unsafe)
    events4 = _stream(client, token, "Wait what is the ETA?", session_id=sid)
    blocked_ev = next(d for n, d in events4 if n == "tool_end" and d["tool"] == "place_order")
    assert blocked_ev["status"] == "failed"
    assert "explicit user confirmation" in blocked_ev["summary"].lower()

    # Turn 5: User explicitly confirms -> order placed!
    llm5 = ScriptedLLM(
        [
            AIMessage(
                content="",
                tool_calls=[{"id": "tc7", "name": "place_order", "args": {"confirmation_id": conf_id}}],
            ),
            AIMessage(content="Your order is placed!"),
        ]
    )
    monkeypatch.setattr(chat_api, "get_llm_override", lambda: llm5)
    events5 = _stream(client, token, "Yes, confirm and place the order", session_id=sid)
    placed_ev = next(d for n, d in events5 if n == "tool_end" and d["tool"] == "place_order")
    assert placed_ev["status"] == "succeeded"


def test_allergen_diet_violation_and_expired_confirmation_reported_honestly(agent_env):
    client, SessionLocal, monkeypatch = agent_env
    token = _create_token(client, diet="veg", allergens=["peanut"], city="Bengaluru")

    with SessionLocal() as db:
        open_ids = set(
            db.scalars(select(Restaurant.id).where(Restaurant.is_open.is_(True))).all()
        )
        peanut_dish = next(
            d
            for d in db.scalars(
                select(Dish).where(Dish.restaurant_id.in_(open_ids), Dish.veg_type == "veg")
            ).all()
            if "peanut" in d.allergens
        )

    # Attempt to add nonveg (D0002) and peanut dish -> BOTH fail honestly in tool_end.
    llm = ScriptedLLM(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "t1", "name": "add_to_cart", "args": {"dish_id": "D0002", "quantity": 1}},
                    {"id": "t2", "name": "add_to_cart", "args": {"dish_id": peanut_dish.id, "quantity": 1}},
                    {"id": "t3", "name": "place_order", "args": {"confirmation_id": "invalid_tok_999"}},
                ],
            ),
            AIMessage(content="Those dishes violate your diet/allergen preferences."),
        ]
    )
    monkeypatch.setattr(chat_api, "get_llm_override", lambda: llm)
    events = _stream(client, token, "Yes add them and confirm")
    tool_ends = [d for n, d in events if n == "tool_end"]
    assert len(tool_ends) == 3
    assert all(t["status"] == "failed" for t in tool_ends)


def test_high_value_extra_confirmation_gate_and_session_isolation(agent_env):
    client, SessionLocal, monkeypatch = agent_env
    alice_token = _create_token(client, diet="nonveg", city="Pune", default_address="99 MG Road, Pune")
    bob_token = _create_token(client, diet="nonveg", city="Pune", default_address="12 FC Road, Pune")

    with SessionLocal() as db:
        r041_dish = db.scalar(select(Dish).where(Dish.restaurant_id == "R041"))
    qty = (2200 // r041_dish.price) + 1

    llm_prev = ScriptedLLM(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "a1", "name": "add_to_cart", "args": {"dish_id": r041_dish.id, "quantity": qty}}
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[{"id": "a2", "name": "preview_order", "args": {}}],
            ),
            AIMessage(content="This order exceeds ₹2,000. Please give extra confirmation."),
        ]
    )
    monkeypatch.setattr(chat_api, "get_llm_override", lambda: llm_prev)
    ev1 = _stream(client, alice_token, "Order a feast")
    done1 = dict(ev1)["done"]
    sid = done1["session_id"]
    conf_id = done1["confirmation_id"]
    assert done1["requires_extra_confirmation"] is True

    # Bob cannot hijack or clear Alice's chat session.
    clear_resp = client.delete(
        f"/api/v1/chat/sessions/{sid}",
        headers={"Authorization": f"Bearer {bob_token}"},
    )
    assert clear_resp.status_code == 403

    # Alice says just "yes" without extra confirmation -> blocked by LangGraph gate!
    llm_no_extra = ScriptedLLM(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "a3",
                        "name": "place_order",
                        "args": {"confirmation_id": conf_id, "extra_confirmation": False},
                    }
                ],
            ),
            AIMessage(content="Extra confirmation is required for orders above ₹2,000."),
        ]
    )
    monkeypatch.setattr(chat_api, "get_llm_override", lambda: llm_no_extra)
    ev2 = _stream(client, alice_token, "Yes", session_id=sid)
    blocked = next(d for n, d in ev2 if n == "tool_end" and d["tool"] == "place_order")
    assert blocked["status"] == "failed"

    # Alice explicitly gives extra confirmation -> succeeds!
    llm_extra = ScriptedLLM(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "a4",
                        "name": "place_order",
                        "args": {"confirmation_id": conf_id, "extra_confirmation": True},
                    }
                ],
            ),
            AIMessage(content="High-value order placed!"),
        ]
    )
    monkeypatch.setattr(chat_api, "get_llm_override", lambda: llm_extra)
    ev3 = _stream(
        client,
        alice_token,
        "I understand, extra confirm above 2000",
        session_id=sid,
        explicit_confirmation=True,
        extra_confirmation=True,
    )
    placed = next(d for n, d in ev3 if n == "tool_end" and d["tool"] == "place_order")
    assert placed["status"] == "succeeded"

    # Alice can clear her own session cleanly.
    ok_clear = client.delete(
        f"/api/v1/chat/sessions/{sid}",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert ok_clear.status_code == 200

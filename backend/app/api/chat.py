"""Streaming SSE chat endpoint connecting the web app to the LangGraph Genie agent."""

from __future__ import annotations

import json
import queue
import threading
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from pydantic import BaseModel, Field

from app.agent.graph import build_genie_graph, create_gemini_llm
from app.agent.mcp_client import TwiggyMCPClient
from app.config import settings
from app.models.user import User
from app.services.security import ensure_owner, get_current_user

router = APIRouter(prefix="/api/v1/chat", tags=["chat"])


@dataclass
class ChatSession:
    """In-memory multi-turn conversation state scoped to a single user."""

    session_id: str
    owner_user_id: uuid.UUID
    messages: list[BaseMessage] = field(default_factory=list)
    last_restaurants: list[dict[str, Any]] = field(default_factory=list)
    last_menu_dishes: list[dict[str, Any]] = field(default_factory=list)
    last_added_dish_id: str | None = None
    pending_confirmation: dict[str, Any] | None = None
    last_order: dict[str, Any] | None = None


_SESSIONS: dict[str, ChatSession] = {}
_SESSIONS_LOCK = threading.Lock()


class ChatStreamRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = None
    explicit_confirmation: bool = False
    extra_confirmation: bool = False


def _sse_event(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data)}\n\n"


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization: Bearer <token> is required for Genie chat.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Authorization header. Expected 'Bearer <token>'.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token.strip()


def _get_or_create_session(session_id: str | None, user: User) -> ChatSession:
    with _SESSIONS_LOCK:
        if session_id and session_id in _SESSIONS:
            sess = _SESSIONS[session_id]
            ensure_owner(user, sess.owner_user_id, "chat session")
            return sess
        new_id = session_id or uuid.uuid4().hex
        sess = ChatSession(session_id=new_id, owner_user_id=user.id)
        _SESSIONS[new_id] = sess
        return sess


def get_llm_override() -> Any:
    """Overridable factory for tests; uses Gemini when GEMINI_API_KEY is configured."""
    return create_gemini_llm()


def get_mcp_client(bearer_token: str) -> TwiggyMCPClient:
    """Overridable factory for tests; connects to MCP_SERVER_URL in live runs."""
    return TwiggyMCPClient(mcp_url=settings.mcp_server_url, bearer_token=bearer_token)


def _chunk_text(text: str, chunk_size: int = 24) -> list[str]:
    if not text:
        return []
    return [text[i : i + chunk_size] for i in range(0, len(text), chunk_size)]


def _extract_ai_text(message: BaseMessage) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
        return "".join(parts)
    return str(content)


@router.post("/stream")
def stream_chat(
    payload: ChatStreamRequest,
    authorization: str | None = Header(default=None, alias="Authorization"),
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """Stream Genie AI responses and honest MCP tool traces over Server-Sent Events."""
    bearer_token = _extract_bearer_token(authorization)
    session = _get_or_create_session(payload.session_id, current_user)
    llm = get_llm_override()

    user_profile = (
        {
            "diet": current_user.profile.diet,
            "allergens": list(current_user.profile.allergens),
            "city": current_user.profile.city,
            "default_address": current_user.profile.default_address,
            "default_lat": current_user.profile.default_lat,
            "default_lng": current_user.profile.default_lng,
            "default_budget": current_user.profile.default_budget,
        }
        if current_user.profile
        else {}
    )

    def event_stream():
        if llm is None:
            yield _sse_event(
                "error",
                {
                    "detail": (
                        "GEMINI_API_KEY is not configured. Add your Gemini API key to "
                        "backend/.env (never hardcode it) and restart the backend server."
                    )
                },
            )
            return

        event_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
        final_holder: dict[str, Any] = {}

        def on_event(ev: dict[str, Any]) -> None:
            event_queue.put(ev)

        def run_agent() -> None:
            try:
                mcp_client = get_mcp_client(bearer_token)
                graph = build_genie_graph(llm=llm, mcp_client=mcp_client, on_event=on_event)
                initial_state = {
                    "messages": [*session.messages, HumanMessage(content=payload.message)],
                    "user_profile": user_profile,
                    "last_restaurants": session.last_restaurants,
                    "last_menu_dishes": session.last_menu_dishes,
                    "last_added_dish_id": session.last_added_dish_id,
                    "pending_confirmation": session.pending_confirmation,
                    "last_order": session.last_order,
                    "latest_ui_data": {},
                    "explicit_confirm_flag": payload.explicit_confirmation,
                    "extra_confirm_flag": payload.extra_confirmation,
                    "tool_events": [],
                    "steps": 0,
                }
                result = graph.invoke(initial_state)
                final_holder["result"] = result
            except Exception as exc:
                safe_msg = str(exc).replace(bearer_token, "[REDACTED]")
                final_holder["error"] = safe_msg
            finally:
                event_queue.put(None)

        worker = threading.Thread(target=run_agent, daemon=True)
        worker.start()

        while True:
            item = event_queue.get()
            if item is None:
                break
            ev_name = item.pop("event", "message")
            yield _sse_event(ev_name, item)

        worker.join(timeout=1.0)

        if "error" in final_holder:
            yield _sse_event("error", {"detail": final_holder["error"]})
            return

        result = final_holder["result"]
        # Persist updated multi-turn state for follow-up messages.
        with _SESSIONS_LOCK:
            session.messages = list(result.get("messages") or [])
            session.last_restaurants = list(result.get("last_restaurants") or [])
            session.last_menu_dishes = list(result.get("last_menu_dishes") or [])
            session.last_added_dish_id = result.get("last_added_dish_id")
            session.pending_confirmation = result.get("pending_confirmation")
            session.last_order = result.get("last_order")

        # Extract final AI reply text and stream it cleanly.
        reply_text = ""
        for msg in reversed(session.messages):
            if isinstance(msg, AIMessage):
                reply_text = _extract_ai_text(msg)
                break

        for chunk in _chunk_text(reply_text):
            yield _sse_event("token", {"text": chunk})

        pending = session.pending_confirmation
        yield _sse_event(
            "done",
            {
                "session_id": session.session_id,
                "message": reply_text,
                "awaiting_confirmation": pending is not None,
                "confirmation_id": pending.get("confirmation_id") if pending else None,
                "requires_extra_confirmation": bool(
                    pending and pending.get("requires_extra_confirmation")
                ),
            },
        )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete("/sessions/{session_id}")
def clear_chat_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Clear conversation history for the authenticated owner's session."""
    with _SESSIONS_LOCK:
        sess = _SESSIONS.get(session_id)
        if sess is None:
            return {"status": "cleared", "session_id": session_id}
        ensure_owner(current_user, sess.owner_user_id, "chat session")
        del _SESSIONS[session_id]
    return {"status": "cleared", "session_id": session_id}

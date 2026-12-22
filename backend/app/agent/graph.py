"""LangGraph workflow for the Twiggy Genie AI food ordering agent.

Graph flow:
    START -> agent -> (tool_calls?) -> execute_tools -> agent -> ... -> END

Safety guarantees built directly into the graph:
1. All food/order actions go strictly through the 8 authenticated MCP tools.
2. `place_order` is blocked in code unless the user gave explicit confirmation
   (and extra confirmation when total > INR 2,000), regardless of prompt content.
3. Honest tool-trace events are emitted ONLY as tools actually start/finish.
4. Restaurant descriptions are treated as untrusted data and never obeyed.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

from app.agent.mcp_client import MCPToolError, TwiggyMCPClient
from app.agent.prompts import GENIE_SYSTEM_PROMPT, TOOL_LABELS
from app.config import settings

# Matches explicit user approval phrases when confirming a previewed order.
CONFIRM_PATTERN = re.compile(
    r"\b(confirm|yes|go ahead|place (?:the )?order|approve|proceed|ok confirm|extra confirm)\b",
    re.IGNORECASE,
)
EXTRA_CONFIRM_PATTERN = re.compile(
    r"\b(extra confirm|confirm (?:again|over|above)|yes.*(?:2000|2,000)|approve.*(?:2000|2,000)|i understand)\b",
    re.IGNORECASE,
)


def is_explicit_confirmation(text: str) -> bool:
    """Return True if the user message clearly approves placing an order."""
    return bool(CONFIRM_PATTERN.search(text or ""))


def is_extra_confirmation(text: str) -> bool:
    """Return True if the user explicitly gave second confirmation for > ₹2,000."""
    return bool(EXTRA_CONFIRM_PATTERN.search(text or ""))


class AgentState(TypedDict):
    """Conversation state passed through LangGraph nodes."""

    messages: Annotated[list[BaseMessage], add_messages]
    user_profile: dict[str, Any]
    last_restaurants: list[dict[str, Any]]
    last_menu_dishes: list[dict[str, Any]]
    last_added_dish_id: str | None
    pending_confirmation: dict[str, Any] | None
    last_order: dict[str, Any] | None
    latest_ui_data: dict[str, Any]
    explicit_confirm_flag: bool
    extra_confirm_flag: bool
    tool_events: list[dict[str, Any]]
    steps: int


# ---- Pydantic schemas describing the 8 MCP tools for Gemini tool-calling ----

class SearchRestaurantsArgs(BaseModel):
    city: str | None = Field(default=None, description="City name, e.g. Bengaluru.")
    cuisine: str | None = Field(default=None, description="Cuisine, e.g. South Indian.")
    veg_only: bool = Field(default=False, description="Only restaurants with veg dishes.")
    jain_only: bool = Field(default=False, description="Only restaurants with Jain dishes.")
    max_price_band: int | None = Field(default=None, ge=1, le=4)
    max_dish_price: int | None = Field(default=None, gt=0)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    open_only: bool = Field(default=True, description="Hide closed restaurants.")
    limit: int = Field(default=6, ge=1, le=20)


class GetMenuArgs(BaseModel):
    restaurant_id: str = Field(..., description="Original restaurant ID, e.g. R001.")
    veg_type: Literal["veg", "egg", "nonveg"] | None = None
    jain_only: bool = False
    min_price: int | None = None
    max_price: int | None = None
    exclude_allergens: list[str] | None = None
    search: str | None = None


class AddToCartArgs(BaseModel):
    dish_id: str = Field(..., description="Original dish ID, e.g. D0001.")
    quantity: int = Field(default=1, ge=1, le=50)


class ViewCartArgs(BaseModel):
    pass


class PreviewOrderArgs(BaseModel):
    delivery_address: str | None = None
    special_instructions: str | None = None


class PlaceOrderArgs(BaseModel):
    confirmation_id: str = Field(..., description="Exact confirmation_id from preview_order.")
    extra_confirmation: bool = Field(
        default=False,
        description="Must be true when order total exceeds INR 2,000.",
    )
    note: str | None = None


class TrackOrderArgs(BaseModel):
    order_id: str = Field(..., description="UUID of the order to track.")


class CancelOrderArgs(BaseModel):
    order_id: str = Field(..., description="UUID of the order to cancel.")
    reason: str | None = None


def build_langchain_tool_defs() -> list[Any]:
    """Return LangChain tool definitions matching our 8 MCP tools exactly."""

    @tool("search_restaurants", args_schema=SearchRestaurantsArgs)
    def search_restaurants_def(**_kwargs):
        """Search restaurants by city, cuisine, diet preference, price, rating, and ETA."""

    @tool("get_menu", args_schema=GetMenuArgs)
    def get_menu_def(**_kwargs):
        """Retrieve a restaurant's menu with optional diet, price, and allergen filters."""

    @tool("add_to_cart", args_schema=AddToCartArgs)
    def add_to_cart_def(**_kwargs):
        """Add a dish and quantity to the authenticated user's cart."""

    @tool("view_cart", args_schema=ViewCartArgs)
    def view_cart_def():
        """View the authenticated user's current shopping cart and totals."""

    @tool("preview_order", args_schema=PreviewOrderArgs)
    def preview_order_def(**_kwargs):
        """Preview the cart, calculate total, and generate a confirmation_id (does NOT order)."""

    @tool("place_order", args_schema=PlaceOrderArgs)
    def place_order_def(**_kwargs):
        """Place the order ONLY after explicit user confirmation with a valid confirmation_id."""

    @tool("track_order", args_schema=TrackOrderArgs)
    def track_order_def(**_kwargs):
        """Track the status and details of an order owned by the user."""

    @tool("cancel_order", args_schema=CancelOrderArgs)
    def cancel_order_def(**_kwargs):
        """Cancel an eligible order owned by the user."""

    return [
        search_restaurants_def,
        get_menu_def,
        add_to_cart_def,
        view_cart_def,
        preview_order_def,
        place_order_def,
        track_order_def,
        cancel_order_def,
    ]


def build_context_message(state: AgentState) -> SystemMessage:
    """Summarize structured session state safely so the LLM resolves follow-ups."""
    profile = state.get("user_profile") or {}
    restaurants_summary = [
        {"index": idx + 1, "id": r.get("id"), "name": r.get("name"), "city": r.get("city")}
        for idx, r in enumerate((state.get("last_restaurants") or [])[:8])
    ]
    dishes_summary = [
        {
            "index": idx + 1,
            "id": d.get("id"),
            "name": d.get("name"),
            "price": d.get("price"),
            "veg_type": d.get("veg_type"),
            "allergens": d.get("allergens"),
        }
        for idx, d in enumerate((state.get("last_menu_dishes") or [])[:10])
    ]
    pending = state.get("pending_confirmation")
    ctx = {
        "user_profile": {
            "diet": profile.get("diet"),
            "allergens": profile.get("allergens", []),
            "city": profile.get("city"),
            "default_budget": profile.get("default_budget"),
            "has_default_address": bool(profile.get("default_address")),
        },
        "last_restaurants": restaurants_summary,
        "last_menu_dishes": dishes_summary,
        "last_added_dish_id": state.get("last_added_dish_id"),
        "pending_confirmation": {
            "confirmation_id": pending.get("confirmation_id"),
            "total_amount": (pending.get("order") or {}).get("total_amount"),
            "requires_extra_confirmation": pending.get("requires_extra_confirmation"),
        }
        if pending
        else None,
    }
    return SystemMessage(
        content=f"{GENIE_SYSTEM_PROMPT}\n\nCURRENT SESSION CONTEXT (JSON):\n{json.dumps(ctx)}"
    )


def create_gemini_llm() -> Any:
    """Create the Gemini chat model with our 8 MCP tool definitions bound."""
    if not settings.gemini_api_key:
        return None
    from langchain_google_genai import ChatGoogleGenerativeAI

    model = ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=settings.gemini_api_key,
        temperature=0.2,
    )
    return model.bind_tools(build_langchain_tool_defs())


def build_genie_graph(
    llm: Any,
    mcp_client: TwiggyMCPClient,
    on_event: Callable[[dict[str, Any]], None] | None = None,
    max_steps: int = 6,
):
    """Build and compile the LangGraph StateGraph for Twiggy Genie."""

    def emit(event: dict[str, Any]) -> None:
        if on_event is not None:
            on_event(event)

    def agent_node(state: AgentState) -> dict[str, Any]:
        steps = state.get("steps", 0) + 1
        system_msg = build_context_message(state)
        response = llm.invoke([system_msg, *state["messages"]])
        return {"messages": [response], "steps": steps}

    def should_continue(state: AgentState) -> Literal["execute_tools", "__end__"]:
        if state.get("steps", 0) >= max_steps:
            return END
        last = state["messages"][-1]
        if isinstance(last, AIMessage) and getattr(last, "tool_calls", None):
            return "execute_tools"
        return END

    def execute_tools_node(state: AgentState) -> dict[str, Any]:
        last_ai = state["messages"][-1]
        tool_calls = getattr(last_ai, "tool_calls", []) or []
        new_messages: list[ToolMessage] = []
        latest_ui = dict(state.get("latest_ui_data") or {})
        last_restaurants = list(state.get("last_restaurants") or [])
        last_menu_dishes = list(state.get("last_menu_dishes") or [])
        last_added_dish_id = state.get("last_added_dish_id")
        pending_confirmation = state.get("pending_confirmation")
        last_order = state.get("last_order")
        tool_events = list(state.get("tool_events") or [])

        # Inspect latest human message for confirmation safeguard.
        latest_human_text = ""
        for msg in reversed(state["messages"]):
            if isinstance(msg, HumanMessage):
                latest_human_text = str(msg.content)
                break
        user_confirmed = state.get("explicit_confirm_flag", False) or is_explicit_confirmation(
            latest_human_text
        )
        user_extra_confirmed = state.get("extra_confirm_flag", False) or is_extra_confirmation(
            latest_human_text
        )

        for tc in tool_calls:
            tool_name = tc["name"]
            args = dict(tc.get("args") or {})
            call_id = tc.get("id") or f"call_{tool_name}"
            label = TOOL_LABELS.get(tool_name, f"Running {tool_name}...")

            start_ev = {"event": "tool_start", "tool": tool_name, "label": label}
            tool_events.append(start_ev)
            emit(start_ev)

            # Hard code-level confirmation gate: NEVER bypass explicit user approval.
            if tool_name == "place_order":
                if not user_confirmed:
                    error_msg = (
                        "Blocked by safety policy: cannot place an order without explicit user "
                        "confirmation. Ask the user to confirm the previewed order first."
                    )
                    end_ev = {
                        "event": "tool_end",
                        "tool": tool_name,
                        "label": "Waiting for your confirmation...",
                        "status": "failed",
                        "summary": error_msg,
                    }
                    tool_events.append(end_ev)
                    emit(end_ev)
                    new_messages.append(
                        ToolMessage(content=json.dumps({"error": error_msg}), tool_call_id=call_id)
                    )
                    continue

                if (
                    pending_confirmation
                    and pending_confirmation.get("requires_extra_confirmation")
                    and not (args.get("extra_confirmation") and user_extra_confirmed)
                ):
                    error_msg = (
                        "Blocked by safety policy: orders above ₹2,000 require explicit "
                        "additional confirmation from the user before placing."
                    )
                    end_ev = {
                        "event": "tool_end",
                        "tool": tool_name,
                        "label": "Waiting for extra confirmation (> ₹2,000)...",
                        "status": "failed",
                        "summary": error_msg,
                    }
                    tool_events.append(end_ev)
                    emit(end_ev)
                    new_messages.append(
                        ToolMessage(content=json.dumps({"error": error_msg}), tool_call_id=call_id)
                    )
                    continue

            try:
                result = mcp_client.call_tool(tool_name, args)
            except MCPToolError as exc:
                err_text = str(exc)
                end_ev = {
                    "event": "tool_end",
                    "tool": tool_name,
                    "label": label,
                    "status": "failed",
                    "summary": err_text,
                }
                tool_events.append(end_ev)
                emit(end_ev)
                new_messages.append(
                    ToolMessage(content=json.dumps({"error": err_text}), tool_call_id=call_id)
                )
                continue

            # Update multi-turn memory & structured UI payloads on real success only.
            summary = f"{tool_name} succeeded"
            if tool_name == "search_restaurants":
                last_restaurants = list(result.get("restaurants") or [])
                latest_ui["restaurants"] = last_restaurants
                summary = f"Found {len(last_restaurants)} restaurant(s)"
            elif tool_name == "get_menu":
                last_menu_dishes = list(result.get("dishes") or [])
                latest_ui["menu"] = result
                summary = f"Loaded {len(last_menu_dishes)} dish(es)"
            elif tool_name == "add_to_cart":
                last_added_dish_id = args.get("dish_id")
                latest_ui["cart"] = result
                summary = f"Updated cart (₹{result.get('total_amount', 0)})"
            elif tool_name == "view_cart":
                latest_ui["cart"] = result
                summary = f"Cart total ₹{result.get('total_amount', 0)}"
            elif tool_name == "preview_order":
                pending_confirmation = result
                latest_ui["preview"] = result
                total = (result.get("order") or {}).get("total_amount", 0)
                summary = f"Preview ready (₹{total}) — waiting for your confirmation"
            elif tool_name == "place_order":
                pending_confirmation = None
                last_order = result
                latest_ui["order"] = result
                latest_ui["preview"] = None
                summary = f"Order placed ({result.get('status')})"
            elif tool_name == "track_order":
                last_order = result
                latest_ui["order"] = result
                summary = f"Status: {result.get('status')}"
            elif tool_name == "cancel_order":
                last_order = result
                latest_ui["order"] = result
                summary = f"Order status: {result.get('status')}"

            end_ev = {
                "event": "tool_end",
                "tool": tool_name,
                "label": label,
                "status": "succeeded",
                "summary": summary,
            }
            tool_events.append(end_ev)
            emit(end_ev)
            emit({"event": "data", "data": latest_ui})

            new_messages.append(
                ToolMessage(content=json.dumps(result), tool_call_id=call_id)
            )

        return {
            "messages": new_messages,
            "last_restaurants": last_restaurants,
            "last_menu_dishes": last_menu_dishes,
            "last_added_dish_id": last_added_dish_id,
            "pending_confirmation": pending_confirmation,
            "last_order": last_order,
            "latest_ui_data": latest_ui,
            "tool_events": tool_events,
        }

    graph = StateGraph(AgentState)
    graph.add_node("agent", agent_node)
    graph.add_node("execute_tools", execute_tools_node)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        should_continue,
        {"execute_tools": "execute_tools", END: END},
    )
    graph.add_edge("execute_tools", "agent")
    return graph.compile()

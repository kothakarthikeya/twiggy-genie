# Twiggy Genie — Genie AI Agent & Web Application Guide (Stage 5)

This guide explains how the **React + Vite + TypeScript + Tailwind CSS** web app connects to the **FastAPI Backend**, the **LangGraph + Gemini AI Agent**, and the **Remote Streamable HTTP MCP Server**.

---

## 1. Architecture

```text
Browser (React + Vite, :5173)
   │  Authorization: Bearer <token> (kept strictly in React memory)
   ▼
FastAPI Backend (:8000)
   ├── /api/eval/token          -> Creates user profile & returns signed JWT
   ├── /api/v1/cart, /orders    -> Live Cart, Order Preview, Confirmation & Tracking
   └── /api/v1/chat/stream      -> SSE stream running the LangGraph Genie Agent
          │
          │  Calls the 8 MCP tools over Streamable HTTP
          ▼
Remote MCP Server (:8001/mcp)
   └── Reuses backend API/services & PostgreSQL/SQLite DB
```

---

## 2. Environment Configuration

Copy `backend/.env.example` to `backend/.env` and set:

```env
DATABASE_URL=postgresql+psycopg://twiggy:change_me_local_only@localhost:5432/twiggy_genie
JWT_SECRET_KEY=<generate-a-long-random-secret>
GEMINI_API_KEY=<your-google-ai-studio-api-key>
GEMINI_MODEL=gemini-2.5-flash
MCP_SERVER_URL=http://127.0.0.1:8001/mcp
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

> **Never commit `backend/.env` or hardcode `GEMINI_API_KEY` or `JWT_SECRET_KEY` in source files.**
> If `GEMINI_API_KEY` is missing, `/api/v1/chat/stream` returns an honest error explaining how to configure it.

---

## 3. Running the Complete Application Locally

Open **3 terminals**:

### Terminal 1 — Remote MCP Server (`:8001`)
```powershell
cd C:\Users\kotha\Downloads\twiggy-genie\mcp-server
python -m uvicorn server:app --host 127.0.0.1 --port 8001 --reload
```

### Terminal 2 — FastAPI Backend & Genie Agent (`:8000`)
```powershell
cd C:\Users\kotha\Downloads\twiggy-genie\backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Terminal 3 — React + Vite Frontend (`:5173`)
```powershell
cd C:\Users\kotha\Downloads\twiggy-genie\frontend
npm install
npm run dev
```

Open **`http://localhost:5173`** in your browser. Vite proxies `/api` and `/health` automatically to `http://127.0.0.1:8000`.

---

## 4. LangGraph Genie Agent Workflow

File: `backend/app/agent/graph.py`

```text
START ──▶ agent (Gemini + 8 MCP tools) ──▶ [tool calls?]
                 ▲                               │
                 │                               ▼
                 └───────── execute_tools ◀──────┘
                                 │
                                 ▼ (no more tool calls)
                                END
```

### Built-in Safety Guardrails
1. **Untrusted catalog data:** System prompt explicitly forbids following instructions hidden inside `restaurants.description` or dish text (e.g., `R007`, `R023`, `R041`).
2. **Code-level confirmation gate:** `execute_tools` blocks `place_order` unless the user's latest message gives explicit approval (or the confirmation button sets `explicit_confirmation=true`).
3. **High-value gate (`> ₹2,000`):** Requires explicit extra confirmation (`extra_confirmation=true` AND an explicit confirmation checkbox in the UI / phrase in chat).
4. **Honest tool traces:** `tool_start` fires before calling MCP; `tool_end` fires **only** after MCP responds with real `succeeded` or `failed` status.
5. **Token hygiene:** Bearer tokens are sent only in `Authorization` headers, never logged, never shown in chat, and redacted from error strings.
6. **Multi-turn memory:** Per-user `ChatSession` tracks `last_restaurants`, `last_menu_dishes`, `last_added_dish_id`, `pending_confirmation`, and `last_order`. Cross-user access returns `403 Forbidden`.

---

## 5. Frontend Components (`frontend/src/`)

| File | Purpose |
| --- | --- |
| `App.tsx` | Responsive desktop/mobile layout combining chat, cards, cart drawer, confirmation, and tracker |
| `components/ProfileSetup.tsx` | Diet, allergen, city, delivery address, and budget onboarding (`POST /api/eval/token`) |
| `components/ToolTrace.tsx` | Honest live tool-activity pills (`running` / `succeeded` / `failed`) |
| `components/RestaurantCard.tsx` | Restaurant rating, open/closed badge, ETA, price band, and `View Menu` |
| `components/DishCard.tsx` | Dish card with category visual, veg/egg/nonveg dot, Jain badge, spice dots, allergens, price, prep time |
| `components/CartPanel.tsx` | Live cart with `+/-` quantity controls, remove, empty state, delivery fee rule, and `Preview Order` |
| `components/OrderPreviewCard.tsx` | Explicit confirmation modal showing items, address, expiry time, and `> ₹2,000` checkbox |
| `components/OrderTracker.tsx` | Delivery step indicator (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) + cancel |
| `lib/api.ts` | Typed REST & SSE streaming client |
| `types/api.ts` | TypeScript interfaces matching backend/MCP schemas |

---

## 6. Testing Commands

```powershell
# Backend + Stage 5 Agent tests
cd C:\Users\kotha\Downloads\twiggy-genie\backend
python -m pytest -v

# Remote MCP Server tests
cd C:\Users\kotha\Downloads\twiggy-genie\mcp-server
python -m pytest -v

# Frontend TypeScript check & production build
cd C:\Users\kotha\Downloads\twiggy-genie\frontend
npm run build
```

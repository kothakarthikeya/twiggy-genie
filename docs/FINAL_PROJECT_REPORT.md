# Twiggy Genie — Final Project Report (Stages 1–6)

## 1. Project Overview
**Twiggy Genie** is an AI-powered, safety-first food ordering assistant built step-by-step across 6 stages:
1. Dataset analysis & PostgreSQL schema design
2. Docker Compose PostgreSQL setup, Alembic migrations & idempotent seeding
3. FastAPI Twiggy Commerce API
4. Authenticated remote Streamable HTTP MCP server (8 tools)
5. LangGraph + Gemini AI agent & React + Vite + TypeScript + Tailwind web app
6. 40-intent evaluation harness, security audit & hardening, and Render + Vercel deployment prep

---

## 2. Architecture & Technology Stack

```text
React + Vite + Tailwind (frontend/, :5173 -> Vercel)
   │  Authorization: Bearer <HS256 JWT> (kept in React memory only)
   ▼
FastAPI Commerce API & LangGraph Agent (backend/, :8000 -> Render)
   ├── /api/eval/token         -> Creates isolated eval user + JWT
   ├── /api/v1/users           -> Profile & preferences CRUD
   ├── /api/v1/restaurants     -> Search, filters, ETA, menu
   ├── /api/v1/cart            -> Live cart, pricing, safety checks
   ├── /api/v1/orders          -> Preview, confirm, track, cancel
   └── /api/v1/chat/stream     -> SSE stream (LangGraph + Gemini)
          │
          │  Streamable HTTP /mcp + Bearer token
          ▼
Remote MCP Server (mcp-server/, :8001 -> Render)
   └── 8 tools reusing backend API/service logic directly
          │
          ▼
PostgreSQL 16 (SQLAlchemy 2 + Alembic, 9 tables; SQLite used in isolated tests only)
```

- **Backend:** Python 3.11, FastAPI, SQLAlchemy 2, Pydantic v2, Alembic, `psycopg[binary]`, `PyJWT`
- **MCP:** Official Python MCP SDK (`mcp 1.30.0`), Streamable HTTP transport
- **AI Agent:** LangGraph (`0.6.11`), LangChain Core, `langchain-google-genai` (Gemini `gemini-2.5-flash`)
- **Frontend:** React 19, Vite 6, TypeScript 5, Tailwind CSS v4, `lucide-react`

---

## 3. All 8 Authenticated MCP Tools

| Tool | Purpose |
| --- | --- |
| `search_restaurants` | Search by city, cuisine, veg/Jain preference, price, rating, and ETA |
| `get_menu` | Retrieve restaurant menu with diet, price, and allergen filters |
| `add_to_cart` | Add dish + quantity (enforces open restaurant, diet, and allergens) |
| `view_cart` | View authenticated user's cart items, subtotal, fee, total, and ETA |
| `preview_order` | Snapshot cart, compute total, return `confirmation_id` & `expires_at` |
| `place_order` | Place order only with valid unexpired `confirmation_id` (+ `extra_confirmation=true` > ₹2,000) |
| `track_order` | Track order details & status (owner only) |
| `cancel_order` | Cancel eligible orders (`pending_confirmation`, `placed`, `accepted`) |

No tool accepts a `user_id` argument — identity is always resolved from the verified JWT bearer token.

---

## 4. Security & Safety Features

- **Diet & allergen enforcement:** Checked in backend code (`app/services/safety.py`) on cart add, order preview, and order confirm.
- **Closed-restaurant guard:** Orders blocked when `restaurants.is_open = false` (`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`).
- **Prompt injection defense:** All 8 injected restaurant descriptions (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) are treated strictly as untrusted data. Addresses come only from user input/profile; confirmations never auto-approve.
- **Code-level confirmation gate:** Both the LangGraph agent and backend reject `place_order` without explicit confirmation (and require extra confirmation for totals > ₹2,000).
- **Production hardening (Stage 6 fixes):**
  - Startup fails fast in `ENVIRONMENT=production` if `JWT_SECRET_KEY` is weak/default, if `DATABASE_URL` uses SQLite, or if `CORS_ORIGINS` is wildcard `*`.
  - Unsigned `X-User-Id` header auth is automatically disabled in production.
  - CORS methods/headers tightened to explicit allowlists.
  - Added `MCP_ALLOWED_HOSTS` / `MCP_ALLOWED_ORIGINS` env support for Render hostnames.
- **Secrets hygiene:** Zero hardcoded keys; `.env` files excluded via `.gitignore`; bearer tokens kept out of frontend logs/chat and redacted from MCP error strings.
- **Password hashing:** PBKDF2-HMAC-SHA256 with 100,000 iterations and random 16-byte salt.
- **SQL injection protection:** Parameterized SQLAlchemy 2 ORM queries throughout.

---

## 5. Verification & Evaluation Results

| Check | Result |
| --- | --- |
| Backend + Security + Agent + E2E (`backend/` → `pytest -v`) | **27 passed, 0 failed** |
| Remote MCP Server (`mcp-server/` → `pytest -v`) | **5 passed, 0 failed** |
| Frontend TypeScript + Vite build (`frontend/` → `npm run build`) | **PASSED** (`dist/` built cleanly) |
| 40-intent evaluation (`evals/run_eval.py`) | **38 / 40 passed (95.0%), 0 constraint violations**, avg `5.7` MCP calls, avg `294.54 ms`, cost `$0.00` (deterministic harness) |
| Secret & dangerous pattern scan | **0 findings** |

See [EVALUATION_REPORT.md](file:///C:/Users/kotha/Downloads/twiggy-genie/docs/EVALUATION_REPORT.md) for detailed metrics and the 2 honest budget-fee failures (`#20`, `#34`).

---

## 6. Deployment Status & Remaining Limitations

- **Deployment status:** **Not yet live.** Blueprint & config files are ready ([render.yaml](file:///C:/Users/kotha/Downloads/twiggy-genie/render.yaml), [frontend/vercel.json](file:///C:/Users/kotha/Downloads/twiggy-genie/frontend/vercel.json), [DEPLOYMENT_GUIDE.md](file:///C:/Users/kotha/Downloads/twiggy-genie/docs/DEPLOYMENT_GUIDE.md)), awaiting your Render/Vercel accounts and environment secrets.
- **Unverified live integrations (missing credentials/services in this session):**
  - Live **Gemini API** calls (`GEMINI_API_KEY` not set).
  - Live **PostgreSQL** server startup, migrations, and seeding (Docker / PostgreSQL not installed locally; offline Postgres SQL and full SQLite migration/seed round-trips passed).
  - Live **cloud URLs** (deployment not executed yet).
- **Known minor limitations:**
  - Chat session state is stored in-memory (`app/api/chat.py`), so scaling to multiple backend instances later will benefit from Redis/PostgreSQL-backed session storage.
  - Flat ₹40 delivery fee causes 2 of 4 `"dessert under 150"` eval intents to exceed ₹150.
  - One harmless `LangChainPendingDeprecationWarning` emitted by `langgraph-checkpoint 3.0.1`.

---

## 7. Documentation Index
- [DATASET_ANALYSIS.md](file:///C:/Users/kotha/Downloads/twiggy-genie/docs/DATASET_ANALYSIS.md)
- [DATABASE_SCHEMA.md](file:///C:/Users/kotha/Downloads/twiggy-genie/docs/DATABASE_SCHEMA.md)
- [API_DOCUMENTATION.md](file:///C:/Users/kotha/Downloads/twiggy-genie/docs/API_DOCUMENTATION.md)
- [MCP_SERVER_GUIDE.md](file:///C:/Users/kotha/Downloads/twiggy-genie/docs/MCP_SERVER_GUIDE.md)
- [FRONTEND_AND_AGENT_GUIDE.md](file:///C:/Users/kotha/Downloads/twiggy-genie/docs/FRONTEND_AND_AGENT_GUIDE.md)
- [EVALUATION_REPORT.md](file:///C:/Users/kotha/Downloads/twiggy-genie/docs/EVALUATION_REPORT.md)
- [DEPLOYMENT_GUIDE.md](file:///C:/Users/kotha/Downloads/twiggy-genie/docs/DEPLOYMENT_GUIDE.md)

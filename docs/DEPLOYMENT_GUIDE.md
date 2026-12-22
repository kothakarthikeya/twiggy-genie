# Twiggy Genie — Deployment Guide (Stage 6)

> **Deployment status:** Production configuration files are **created and verified locally**, but **no live cloud services have been deployed yet** (no Render/Vercel/PostgreSQL credentials are connected in this session). Do **not** deploy with SQLite — production startup explicitly rejects SQLite `DATABASE_URL` values.

---

## 1. Deployment Architecture

| Component | Platform | Entry / Config |
| --- | --- | --- |
| **Frontend (React + Vite)** | Vercel | `frontend/vercel.json`, `frontend/.env.example` |
| **Backend API + LangGraph Agent** | Render Web Service | `render.yaml` (`twiggy-genie-api`) |
| **Remote MCP Server (`/mcp`)** | Render Web Service | `render.yaml` (`twiggy-genie-mcp`) |
| **Database** | Render PostgreSQL (or Supabase PostgreSQL) | `render.yaml` (`twiggy-genie-db`) |

---

## 2. Production Security Checks Enforced at Startup

When `ENVIRONMENT=production`, both `twiggy-genie-api` and `twiggy-genie-mcp` **fail fast** if:
- `JWT_SECRET_KEY` is missing, shorter than 32 characters, or still equals the dev placeholder.
- `DATABASE_URL` starts with `sqlite`.
- `CORS_ORIGINS` contains wildcard `*` (credentials are enabled).
- Unsigned `X-User-Id` header auth is **automatically disabled** in production (`ALLOW_HEADER_USER_ID_AUTH=false`).

Generate a strong shared secret before deploying:
```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

---

## 3. Step-by-Step Deployment

### Step 1 — Deploy PostgreSQL, MCP Server, and Backend API on Render
1. Push the repository to GitHub (confirm `.gitignore` blocks `.env` files — **no secrets in Git**).
2. In Render Dashboard: **New → Blueprint → select this repository**. Render detects [render.yaml](file:///C:/Users/kotha/Downloads/twiggy-genie/render.yaml).
3. Fill in the prompted environment variables:

   **`twiggy-genie-mcp`:**
   - `JWT_SECRET_KEY`: your generated 48-byte random secret (**must match** `twiggy-genie-api`)
   - `MCP_PUBLIC_URL`: `https://<your-mcp-service>.onrender.com`
   - `MCP_ALLOWED_HOSTS`: `<your-mcp-service>.onrender.com`
   - `MCP_ALLOWED_ORIGINS`: `https://<your-vercel-app>.vercel.app`

   **`twiggy-genie-api`:**
   - `JWT_SECRET_KEY`: the exact same secret
   - `GEMINI_API_KEY`: your Google AI Studio Gemini API key
   - `MCP_SERVER_URL`: `https://<your-mcp-service>.onrender.com/mcp`
   - `CORS_ORIGINS`: `https://<your-vercel-app>.vercel.app`

4. Render automatically runs `preDeployCommand`:
   ```bash
   cd backend && alembic upgrade head && python -m scripts.seed_db
   ```
   (Idempotent: safely skips already-seeded rows on redeploys.)
5. Verify both health checks return `{"status": "ok"}`:
   - `https://<your-mcp-service>.onrender.com/health`
   - `https://<your-api-service>.onrender.com/health`

> **Using Supabase PostgreSQL instead of Render PostgreSQL?**
> Replace `DATABASE_URL` on both Render services with your Supabase connection string (`postgresql+psycopg://...`). Ensure SSL mode matches Supabase's requirement (`?sslmode=require`).

### Step 2 — Deploy Frontend on Vercel
1. In Vercel Dashboard: **Add New → Project → select this repository**.
2. Set **Root Directory** to `frontend`.
3. Vercel reads [frontend/vercel.json](file:///C:/Users/kotha/Downloads/twiggy-genie/frontend/vercel.json) automatically.
4. Add environment variable:
   - `VITE_API_BASE_URL` = `https://<your-api-service>.onrender.com`
   - *(Never add `GEMINI_API_KEY`, `JWT_SECRET_KEY`, or `DATABASE_URL` to Vercel!)*
5. Click **Deploy**, then copy the live Vercel URL back into `CORS_ORIGINS` on `twiggy-genie-api` and `MCP_ALLOWED_ORIGINS` on `twiggy-genie-mcp`.

---

## 4. Post-Deployment Verification Checklist

- [ ] `GET https://<api>/health` returns `200 OK` with `"environment": "production"`.
- [ ] `GET https://<mcp>/health` returns `200 OK`.
- [ ] `POST https://<api>/api/eval/token` returns `201 Created` with a JWT `token`.
- [ ] `POST https://<mcp>/mcp` without `Authorization` header returns `401 Unauthorized`.
- [ ] `GET https://<api>/api/v1/restaurants?city=Bengaluru` returns **20** seeded restaurants.
- [ ] Frontend loads on Vercel, creates a session, chats with Gemini, previews an order, requires explicit confirmation, places an order, and tracks status.
- [ ] Attempting to add an allergen dish or order from closed `R013` is blocked.

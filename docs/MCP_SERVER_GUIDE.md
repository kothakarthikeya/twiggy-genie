# Twiggy Genie — Remote MCP Server Guide (Stage 4)

The remote MCP server lives in `mcp-server/` and is built with the **official MCP Python SDK (`mcp 1.30.0`)** using **Streamable HTTP** transport. It reuses the existing backend API/service functions so no business logic is duplicated.

---

## 1. Endpoints

Default local URL (when run on port `8001`):

| Endpoint | Method | Auth | Purpose |
| --- | --- | --- | --- |
| `http://127.0.0.1:8001/mcp` | `POST` / `GET` / `DELETE` | `Authorization: Bearer <token>` | Streamable HTTP MCP endpoint |
| `http://127.0.0.1:8001/api/eval/token` | `POST` | None | Creates a fresh eval user profile & returns `{"token": "..."}` |
| `http://127.0.0.1:8001/health` | `GET` | None | Liveness check |

The backend Commerce API (`http://127.0.0.1:8000`) also exposes `POST /api/eval/token`.

---

## 2. Authentication

1. Every request to `/mcp` **must** include:
   ```http
   Authorization: Bearer <jwt-token>
   ```
2. Tokens are HS256 JWTs signed with `JWT_SECRET_KEY` (configure a long random secret in `backend/.env`).
3. Inside every tool, the authenticated user is resolved strictly from the verified token's `sub` claim via `get_access_token()`.
4. **No tool accepts a `user_id` argument**, preventing callers or prompt injections from accessing another user's cart or orders.
5. Missing, malformed, tampered, or expired tokens return **`401 Unauthorized`**.

### Getting a Token via `POST /api/eval/token`

```powershell
curl -X POST http://127.0.0.1:8001/api/eval/token `
  -H "Content-Type: application/json" `
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":400,"default_address":"42 Indiranagar, Bengaluru"}'
```

Response (`201 Created`):
```json
{ "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..." }
```

---

## 3. Registered MCP Tools (8)

| # | Tool Name | Parameters | Behavior & Safety |
| --- | --- | --- | --- |
| 1 | `search_restaurants` | `city?`, `cuisine?`, `veg_only=false`, `jain_only=false`, `max_price_band?`, `max_dish_price?`, `min_rating?`, `open_only=false`, `user_lat?`, `user_lng?`, `limit=20` | Searches restaurants with ETA; defaults to user's saved lat/lng when available. Descriptions are untrusted data. |
| 2 | `get_menu` | `restaurant_id` (required), `veg_type?` (`veg`/`egg`/`nonveg`), `jain_only=false`, `min_price?`, `max_price?`, `exclude_allergens?`, `search?` | Returns available dishes with allergens, price, rating, and prep time. |
| 3 | `add_to_cart` | `dish_id` (required), `quantity=1` (`1–50`) | Blocks closed restaurants, different-restaurant mixing, diet conflicts, and allergen conflicts. |
| 4 | `view_cart` | *(none)* | Returns the authenticated user's cart, items, subtotal, delivery fee, total, and ETA. |
| 5 | `preview_order` | `delivery_address?`, `delivery_lat?`, `delivery_lng?`, `special_instructions?` | Calculates final total and returns `confirmation_id`, `expires_at`, and `requires_extra_confirmation`. **Never places the order.** |
| 6 | `place_order` | `confirmation_id` (required), `extra_confirmation=false`, `note?` | Verifies owner, expiry, open status, live cart price, and requires `extra_confirmation=true` when total > ₹2,000. |
| 7 | `track_order` | `order_id` (required) | Returns order details & status for the owner only (`403` for other users). |
| 8 | `cancel_order` | `order_id` (required), `reason?` | Cancels only eligible orders (`pending_confirmation`, `placed`, `accepted`) owned by the user. |

---

## 4. Example Streamable HTTP Requests

### List tools
```json
POST /mcp
Authorization: Bearer <token>
Accept: application/json, text/event-stream
Content-Type: application/json

{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/list"
}
```

### Call `add_to_cart`
```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {
    "name": "add_to_cart",
    "arguments": {
      "dish_id": "D0001",
      "quantity": 1
    }
  }
}
```

### Call `preview_order` → `place_order`
```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {
    "name": "preview_order",
    "arguments": {
      "delivery_address": "42 Indiranagar, Bengaluru"
    }
  }
}
```
After obtaining explicit user confirmation for the shown total & address:
```json
{
  "jsonrpc": "2.0",
  "id": 4,
  "method": "tools/call",
  "params": {
    "name": "place_order",
    "arguments": {
      "confirmation_id": "<confirmation_id_from_preview>",
      "extra_confirmation": false
    }
  }
}
```

---

## 5. How to Run Locally

```powershell
cd C:\Users\kotha\Downloads\twiggy-genie\mcp-server
python -m uvicorn server:app --host 127.0.0.1 --port 8001 --reload
```

*(Ensure PostgreSQL is running and migrations/seeding have been completed, or set `DATABASE_URL` in `backend/.env`.)*

---

## 6. How to Test with MCP Inspector

1. Start the MCP server on `http://127.0.0.1:8001`.
2. Generate a bearer token using `POST http://127.0.0.1:8001/api/eval/token`.
3. Launch MCP Inspector (requires Node.js):
   ```powershell
   npx @modelcontextprotocol/inspector
   ```
4. In Inspector UI:
   - **Transport Type:** `Streamable HTTP`
   - **URL:** `http://127.0.0.1:8001/mcp`
   - **Authentication / Header:** `Authorization: Bearer <your-token>`
5. Click **Connect**, verify all **8 tools** appear, and test `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, and `cancel_order`.

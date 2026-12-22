# Twiggy Genie — Commerce API Documentation (Stage 3)

Base URL (local): `http://localhost:8000`
Interactive OpenAPI docs: `http://localhost:8000/docs`

> **Authentication & User Isolation (`X-User-Id`)**
> All profile-read/update, cart, and order endpoints require the `X-User-Id: <user-uuid>` HTTP header. Users can only access their own profile, cart, and orders (cross-user requests return `403 Forbidden`). Before public deployment, replace this header lookup in `app/services/security.py` with signed JWT verification.

---

## Endpoint Summary

| Method | Endpoint | Auth Header | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | No | Service liveness check |
| `POST` | `/api/v1/users` | No | Create user account and optional profile |
| `GET` | `/api/v1/users/{user_id}` | `X-User-Id` | Get user & profile (owner only) |
| `PATCH` | `/api/v1/users/{user_id}/profile` | `X-User-Id` | Update diet, allergens, city, address, coords, budget |
| `GET` | `/api/v1/restaurants` | No | Search & filter restaurants with ETA |
| `GET` | `/api/v1/restaurants/{restaurant_id}` | No | Restaurant details & menu summary |
| `GET` | `/api/v1/restaurants/{restaurant_id}/menu` | No | Get menu with diet, price, and allergen filters |
| `GET` | `/api/v1/cart` | `X-User-Id` | View active cart with subtotal, fee, total & ETA |
| `POST` | `/api/v1/cart/items` | `X-User-Id` | Add dish (checks open status, diet, allergens) |
| `PATCH` | `/api/v1/cart/items/{dish_id}` | `X-User-Id` | Update cart item quantity (`1–50`) |
| `DELETE` | `/api/v1/cart/items/{dish_id}` | `X-User-Id` | Remove dish from cart |
| `POST` | `/api/v1/orders/preview` | `X-User-Id` | Preview order & generate unique confirmation token |
| `POST` | `/api/v1/orders/confirm` | `X-User-Id` | Place order with valid, unexpired token |
| `GET` | `/api/v1/orders` | `X-User-Id` | List current user's orders |
| `GET` | `/api/v1/orders/{order_id}` | `X-User-Id` | Track a specific order (owner only) |
| `PATCH` | `/api/v1/orders/{order_id}/status` | `X-User-Id` | Advance status along delivery lifecycle |
| `POST` | `/api/v1/orders/{order_id}/cancel` | `X-User-Id` | Cancel eligible order |

---

## 1. Users

### `POST /api/v1/users`
Creates a user and optional profile. Passwords are hashed with PBKDF2-HMAC-SHA256 + random salt.

**Request**
```json
{
  "email": "alice@example.com",
  "full_name": "Alice",
  "password": "StrongPassword123",
  "phone": "+919876543210",
  "profile": {
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "default_address": "42 Indiranagar, Bengaluru",
    "default_lat": 12.9716,
    "default_lng": 77.5946,
    "default_budget": 400
  }
}
```
**Response `201 Created`** — returns `UserRead` with generated UUID `id` and normalized lowercase `allergens`.
**Errors:** `409 Conflict` (duplicate email), `422 Unprocessable Entity` (validation error).

### `GET /api/v1/users/{user_id}`
Requires `X-User-Id` matching `user_id`.
**Errors:** `401` (missing/invalid header), `403` (another user's ID), `404` (not found).

### `PATCH /api/v1/users/{user_id}/profile`
Partially updates `diet`, `allergens`, `city`, `default_address`, `default_lat`, `default_lng`, `default_budget`.
```json
{
  "diet": "jain",
  "allergens": ["dairy", "peanut"],
  "default_budget": 350
}
```
**Errors:** `400` (if profile doesn't exist yet and `diet` or `city` is omitted), `401`, `403`.

---

## 2. Restaurants & Menus

### `GET /api/v1/restaurants`
Query parameters:
- `city` (string, case-insensitive)
- `cuisine` (string, case-insensitive)
- `veg_only` (bool) — restaurant has at least one `veg` dish
- `jain_only` (bool) — restaurant has at least one `jain_friendly` veg dish
- `max_price_band` (`1–4`)
- `max_dish_price` (int INR) — restaurant has at least one dish `<= max_dish_price`
- `min_rating` (`0–5`)
- `open_only` (bool, default `false`) — closed restaurants remain visible with `can_accept_orders: false` unless filtered
- `user_lat`, `user_lng` (float) — enables distance-based ETA (`prep_minutes + travel_time`); otherwise uses default `15 min` travel time
- `limit` (`1–120`, default `50`), `offset` (default `0`)

**Response `200 OK` (item example)**
```json
{
  "id": "R001",
  "name": "Chaat Hub 1",
  "city": "Bengaluru",
  "cuisine": "South Indian",
  "description": "South Indian favourites in Bengaluru, cooked fresh.",
  "lat": 13.04221,
  "lng": 77.61355,
  "rating": "4.7",
  "open_hours": "10:00-23:00",
  "is_open": true,
  "price_band": 2,
  "can_accept_orders": true,
  "has_veg_options": true,
  "avg_prep_minutes": 20,
  "estimated_travel_minutes": 29,
  "estimated_delivery_minutes": 49,
  "eta_source": "distance_based"
}
```

### `GET /api/v1/restaurants/{restaurant_id}`
Returns the same fields plus `dish_count`, `veg_dish_count`, `jain_dish_count`, `min_dish_price`, `max_dish_price`.
**Errors:** `404 Not Found`.

### `GET /api/v1/restaurants/{restaurant_id}/menu`
Query parameters: `veg_type` (`veg`/`egg`/`nonveg`), `jain_only` (bool), `min_price`, `max_price`, `exclude_allergens` (comma-separated, e.g. `peanut,dairy`), `search` (dish name substring), `available_only` (default `true`).

---

## 3. Cart

Delivery fee rule: **₹0** for empty carts or subtotals **strictly above ₹500**, otherwise **₹40** flat.

### `GET /api/v1/cart`
Returns active cart (creates an empty one if none exists) with `items`, `subtotal_amount`, `delivery_fee`, `total_amount`, and `estimated_minutes`.

### `POST /api/v1/cart/items`
```json
{ "dish_id": "D0001", "quantity": 2 }
```
**Safety checks enforced automatically:**
- `409 Conflict` if restaurant `is_open = false`
- `409 Conflict` if dish is unavailable
- `409 Conflict` if cart already contains dishes from another restaurant
- `400 Bad Request` if dish conflicts with user's `diet` (`veg`, `jain`, `egg`)
- `400 Bad Request` if dish contains any allergen in `user_profiles.allergens`

### `PATCH /api/v1/cart/items/{dish_id}`
```json
{ "quantity": 3 }
```
Validates `1 <= quantity <= 50`.

### `DELETE /api/v1/cart/items/{dish_id}`
Removes the item. Clears `restaurant_id` when the cart becomes empty.

---

## 4. Orders & Confirmations

Lifecycle:
```text
pending_confirmation -> placed -> accepted -> preparing -> out_for_delivery -> delivered
```
Cancellation is allowed only in: `pending_confirmation`, `placed`, `accepted`.

### `POST /api/v1/orders/preview`
Creates a `pending_confirmation` order snapshot and unique `confirmation_token` (expires in 15 minutes). **Never places an order automatically.**

```json
{
  "delivery_address": "42 Indiranagar, Bengaluru",
  "delivery_lat": 12.9716,
  "delivery_lng": 77.5946,
  "special_instructions": "Ring doorbell"
}
```
If `delivery_address` is omitted and the user has no `default_address`, returns `400 Bad Request` asking for clarification. Never reads addresses or instructions from `restaurants.description`.

### `POST /api/v1/orders/confirm`
Places the order **only** after verifying:
1. Valid, unused, unexpired `confirmation_token` owned by `X-User-Id`
2. Restaurant is still open (`is_open = true`)
3. Live cart still matches `confirmed_amount`, diet, and allergen rules
4. If `total_amount > ₹2,000` (`requires_extra_confirmation = true`), `extra_confirmation` MUST be `true`

```json
{
  "confirmation_token": "your_preview_token",
  "extra_confirmation": false,
  "note": "Confirmed"
}
```
**Errors:** `403` (token belongs to another user), `404` (invalid token), `409` (expired, reused, cart changed, restaurant closed, or missing `extra_confirmation=true` for orders > ₹2,000).

### `GET /api/v1/orders` & `GET /api/v1/orders/{order_id}`
Returns only orders owned by `X-User-Id`.

### `PATCH /api/v1/orders/{order_id}/status`
```json
{ "status": "accepted" }
```
Allowed strict transitions: `placed → accepted → preparing → out_for_delivery → delivered`. Invalid jumps return `409 Conflict`.

### `POST /api/v1/orders/{order_id}/cancel`
```json
{ "reason": "Changed my mind" }
```
Returns `409 Conflict` if order is already `preparing`, `out_for_delivery`, `delivered`, or `cancelled`.

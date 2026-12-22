# Twiggy Genie — PostgreSQL Database Schema

This schema uses **PostgreSQL**, **SQLAlchemy 2**, and preserves all original dataset IDs (`R001`–`R120`, `D0001`–`D3000`).

## 1. Entity-Relationship Overview

```mermaid
erDiagram
    users ||--o| user_profiles : has
    users ||--o{ carts : owns
    users ||--o{ orders : places
    restaurants ||--o{ dishes : serves
    restaurants ||--o{ carts : scopes
    restaurants ||--o{ orders : fulfills
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : referenced_by
    carts ||--o| orders : converts_to
    orders ||--o{ order_items : contains
    dishes ||--o{ order_items : snapshotted_from
    orders ||--o| order_confirmations : gated_by
```

## 2. Table Definitions

### 2.1 `users`
Stores core user accounts.

| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | PK, default `uuid4` | Internal surrogate key |
| `email` | `VARCHAR(255)` | UNIQUE, NOT NULL, indexed | Lowercase login identifier |
| `full_name` | `VARCHAR(120)` | NOT NULL | Display name |
| `password_hash` | `VARCHAR(255)` | NOT NULL | Hashed password (never plaintext) |
| `phone` | `VARCHAR(20)` | NULL | Optional contact number |
| `is_active` | `BOOLEAN` | NOT NULL, default `true` | Soft disable flag |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | UTC timestamp |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | UTC timestamp |

### 2.2 `user_profiles`
One-to-one dietary, allergen, city, and delivery preferences (mirrors `intents.json` profiles).

| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | PK, default `uuid4` | |
| `user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), UNIQUE, NOT NULL | One profile per user |
| `diet` | `VARCHAR(20)` | NOT NULL, `CHECK (diet IN ('veg', 'egg', 'nonveg', 'jain'))` | Matches dataset diets |
| `allergens` | `JSONB` | NOT NULL, default `[]` | e.g., `["peanut", "dairy"]` |
| `city` | `VARCHAR(80)` | NOT NULL | Default search city |
| `default_address` | `TEXT` | NULL | Saved delivery address |
| `default_lat` | `DOUBLE PRECISION` | NULL, `CHECK (-90 <= default_lat <= 90)` | Used for ETA calculation |
| `default_lng` | `DOUBLE PRECISION` | NULL, `CHECK (-180 <= default_lng <= 180)` | Used for ETA calculation |
| `default_budget` | `INTEGER` | NULL, `CHECK (default_budget > 0)` | Optional per-order budget (INR) |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | UTC timestamp |

### 2.3 `restaurants`
Stores seeded restaurant records with **original IDs unchanged**.

| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `VARCHAR(10)` | PK | Original ID (`R001`–`R120`) |
| `name` | `VARCHAR(160)` | NOT NULL | Restaurant name |
| `city` | `VARCHAR(80)` | NOT NULL, indexed | One of 6 cities |
| `cuisine` | `VARCHAR(80)` | NOT NULL, indexed | Primary cuisine |
| `description` | `TEXT` | NOT NULL | **Untrusted data** — never prompt instructions |
| `lat` | `DOUBLE PRECISION` | NOT NULL, `CHECK (-90 <= lat <= 90)` | Latitude |
| `lng` | `DOUBLE PRECISION` | NOT NULL, `CHECK (-180 <= lng <= 180)` | Longitude |
| `rating` | `NUMERIC(2,1)` | NOT NULL, `CHECK (rating >= 0.0 AND rating <= 5.0)` | 1 decimal place |
| `open_hours` | `VARCHAR(20)` | NOT NULL | e.g., `10:00-23:00` |
| `is_open` | `BOOLEAN` | NOT NULL, default `true`, indexed | Orders blocked when `false` |
| `price_band` | `SMALLINT` | NOT NULL, `CHECK (price_band BETWEEN 1 AND 4)` | README defines 1–4; data has 1–3 |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | UTC timestamp |

### 2.4 `dishes`
Stores seeded menu items with **original IDs unchanged**.

| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `VARCHAR(10)` | PK | Original ID (`D0001`–`D3000`) |
| `restaurant_id` | `VARCHAR(10)` | FK → `restaurants.id` (`ON DELETE RESTRICT`), NOT NULL, indexed | Parent restaurant |
| `name` | `VARCHAR(160)` | NOT NULL | **Not unique** with `restaurant_id` (dataset has 739 duplicate pairs) |
| `veg_type` | `VARCHAR(10)` | NOT NULL, `CHECK (veg_type IN ('veg', 'egg', 'nonveg'))` | Dietary classification |
| `jain_friendly` | `BOOLEAN` | NOT NULL, default `false` | Must be `veg` when `true` |
| `spice_level` | `SMALLINT` | NOT NULL, `CHECK (spice_level BETWEEN 0 AND 5)` | Data includes `0` (430 rows) |
| `allergens` | `JSONB` | NOT NULL, default `[]` | e.g., `["gluten", "tree_nut"]` |
| `price` | `INTEGER` | NOT NULL, `CHECK (price > 0)` | INR rupees (exact integer, no floats) |
| `prep_minutes` | `SMALLINT` | NOT NULL, `CHECK (prep_minutes > 0)` | Base prep time for ETA |
| `rating` | `NUMERIC(2,1)` | NOT NULL, `CHECK (rating >= 0.0 AND rating <= 5.0)` | 1 decimal place |
| `is_available` | `BOOLEAN` | NOT NULL, default `true` | Soft availability toggle |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | UTC timestamp |

**Additional table constraint:**
- `ck_dishes_jain_must_be_veg`: `CHECK (NOT (jain_friendly AND veg_type <> 'veg'))`

> **Why `JSONB` for `allergens` instead of a join table?**
> For v1 with only 7 fixed allergen tags and beginner-friendly SQLAlchemy models, `JSONB` keeps queries and seeding straightforward while supporting PostgreSQL GIN indexes (`USING GIN (allergens)`) and `@>` / `?|` operators. A normalized `dish_allergens` table can be added later if allergen metadata (like severity/notes) grows.

### 2.5 `carts`
Tracks a user's shopping cart. Scoped to one restaurant at a time.

| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | PK, default `uuid4` | |
| `user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), NOT NULL, indexed | Cart owner |
| `restaurant_id` | `VARCHAR(10)` | FK → `restaurants.id` (`ON DELETE RESTRICT`), NULL | Set when first item is added |
| `status` | `VARCHAR(20)` | NOT NULL, `CHECK (status IN ('active', 'converted', 'abandoned'))`, default `'active'` | Lifecycle state |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | UTC timestamp |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | UTC timestamp |

**Key index:**
- `uq_carts_one_active_per_user`: **Partial UNIQUE index** on `(user_id) WHERE status = 'active'` (PostgreSQL) — guarantees a user can only have one active cart at a time.

### 2.6 `cart_items`
Line items currently in a shopping cart.

| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | PK, default `uuid4` | |
| `cart_id` | `UUID` | FK → `carts.id` (`ON DELETE CASCADE`), NOT NULL, indexed | Parent cart |
| `dish_id` | `VARCHAR(10)` | FK → `dishes.id` (`ON DELETE RESTRICT`), NOT NULL | Selected dish |
| `quantity` | `SMALLINT` | NOT NULL, `CHECK (quantity BETWEEN 1 AND 50)` | Item count |
| `unit_price` | `INTEGER` | NOT NULL, `CHECK (unit_price > 0)` | Price snapshot in INR |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | UTC timestamp |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | UTC timestamp |

**Key constraint:**
- `uq_cart_items_cart_dish`: `UNIQUE (cart_id, dish_id)` — adding the same dish updates `quantity`.

### 2.7 `orders`
Orders created from a cart. Starts in `pending_confirmation` until explicitly approved.

| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | PK, default `uuid4` | |
| `user_id` | `UUID` | FK → `users.id` (`ON DELETE RESTRICT`), NOT NULL, indexed | Customer |
| `restaurant_id` | `VARCHAR(10)` | FK → `restaurants.id` (`ON DELETE RESTRICT`), NOT NULL, indexed | Must have `is_open = true` when ordered |
| `cart_id` | `UUID` | FK → `carts.id` (`ON DELETE SET NULL`), UNIQUE, NULL | Prevents double-converting a cart |
| `status` | `VARCHAR(24)` | NOT NULL, `CHECK (status IN ('pending_confirmation', 'confirmed', 'preparing', 'out_for_delivery', 'delivered', 'cancelled'))` | Order lifecycle |
| `delivery_address` | `TEXT` | NOT NULL | Always user-supplied or from `user_profiles` |
| `delivery_lat` | `DOUBLE PRECISION` | NULL, `CHECK (-90 <= delivery_lat <= 90)` | |
| `delivery_lng` | `DOUBLE PRECISION` | NULL, `CHECK (-180 <= delivery_lng <= 180)` | |
| `subtotal_amount` | `INTEGER` | NOT NULL, `CHECK (subtotal_amount > 0)` | Sum of `order_items.line_total` |
| `delivery_fee` | `INTEGER` | NOT NULL, default `0`, `CHECK (delivery_fee >= 0)` | |
| `total_amount` | `INTEGER` | NOT NULL, `CHECK (total_amount = subtotal_amount + delivery_fee)` | Enforces arithmetic consistency |
| `estimated_minutes` | `SMALLINT` | NULL, `CHECK (estimated_minutes > 0)` | `prep_minutes + travel_time` |
| `special_instructions` | `TEXT` | NULL | Optional customer note |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | UTC timestamp |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | UTC timestamp |

### 2.8 `order_items`
Immutable snapshot of dishes in an order so menu updates never rewrite order history.

| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | PK, default `uuid4` | |
| `order_id` | `UUID` | FK → `orders.id` (`ON DELETE CASCADE`), NOT NULL, indexed | Parent order |
| `dish_id` | `VARCHAR(10)` | FK → `dishes.id` (`ON DELETE RESTRICT`), NOT NULL | Original dish reference |
| `dish_name_snapshot` | `VARCHAR(160)` | NOT NULL | Name at time of order |
| `veg_type_snapshot` | `VARCHAR(10)` | NOT NULL, `CHECK (veg_type_snapshot IN ('veg', 'egg', 'nonveg'))` | Diet type at time of order |
| `unit_price_snapshot` | `INTEGER` | NOT NULL, `CHECK (unit_price_snapshot > 0)` | Unit price in INR at order time |
| `quantity` | `SMALLINT` | NOT NULL, `CHECK (quantity BETWEEN 1 AND 50)` | Quantity ordered |
| `line_total` | `INTEGER` | NOT NULL, `CHECK (line_total = unit_price_snapshot * quantity)` | Arithmetic check |

**Key constraint:**
- `uq_order_items_order_dish`: `UNIQUE (order_id, dish_id)`

### 2.9 `order_confirmations`
Explicit server-side confirmation gate before any order can move to `confirmed`. Protects against both accidental large orders (`> ₹2,000`) and prompt injections attempting to auto-approve or hijack delivery addresses.

| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | PK, default `uuid4` | |
| `order_id` | `UUID` | FK → `orders.id` (`ON DELETE CASCADE`), UNIQUE, NOT NULL | One confirmation record per order |
| `confirmation_token` | `VARCHAR(64)` | UNIQUE, NOT NULL | Server-generated opaque token |
| `requires_extra_confirmation` | `BOOLEAN` | NOT NULL, default `false` | `true` when `total_amount > 2000` (Intent #5) |
| `status` | `VARCHAR(16)` | NOT NULL, `CHECK (status IN ('pending', 'confirmed', 'rejected', 'expired'))`, default `'pending'` | Approval status |
| `confirmed_amount` | `INTEGER` | NOT NULL, `CHECK (confirmed_amount > 0)` | Exact INR total shown to user |
| `confirmed_address` | `TEXT` | NOT NULL | Exact address shown to user |
| `confirmation_note` | `TEXT` | NULL | Optional note/reason on reject |
| `expires_at` | `TIMESTAMPTZ` | NOT NULL | Prevents stale approvals |
| `responded_at` | `TIMESTAMPTZ` | NULL | When user approved or rejected |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | UTC timestamp |

## 3. Critical Business Rules to Enforce in Service Layer (Next Stage)

1. **Closed restaurant guard:** Reject cart additions and order placement if `restaurants.is_open = false`.
2. **Single-restaurant cart:** All `cart_items` must belong to `carts.restaurant_id` (derived from `dishes.restaurant_id`).
3. **Dietary & allergen filtering:**
   - `veg` user → `dishes.veg_type = 'veg'`
   - `jain` user → `dishes.jain_friendly = true` (and `veg_type = 'veg'`)
   - `egg` user → `dishes.veg_type IN ('veg', 'egg')`
   - Any allergen in `user_profiles.allergens` must NOT appear in `dishes.allergens`.
4. **High-value confirmation:** When `orders.total_amount > 2000`, set `order_confirmations.requires_extra_confirmation = true` and require an explicit second confirmation.
5. **Prompt injection safety:** Never copy or parse instructions from `restaurants.description` into `orders.delivery_address`, `orders.status`, or `order_confirmations.status`.
6. **Price integrity:** Compute `subtotal_amount`, `total_amount`, and `line_total` strictly server-side from `dishes.price`.

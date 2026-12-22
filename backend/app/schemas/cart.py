"""Pydantic v2 schemas for shopping carts and cart items."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

CartStatus = Literal["active", "converted", "abandoned"]


class CartItemCreate(BaseModel):
    dish_id: str = Field(..., pattern=r"^D\d{4,}$")
    quantity: int = Field(default=1, ge=1, le=50)


class CartItemUpdate(BaseModel):
    quantity: int = Field(..., ge=1, le=50)


class CartItemRead(BaseModel):
    id: UUID
    dish_id: str
    quantity: int
    unit_price: int

    model_config = ConfigDict(from_attributes=True)


class CartItemDetailRead(CartItemRead):
    dish_name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    prep_minutes: int
    line_total: int


class CartRead(BaseModel):
    id: UUID
    user_id: UUID
    restaurant_id: str | None
    status: CartStatus
    items: list[CartItemRead] = Field(default_factory=list)
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CartDetailRead(BaseModel):
    id: UUID
    user_id: UUID
    restaurant_id: str | None
    restaurant_name: str | None
    restaurant_is_open: bool | None
    status: CartStatus
    items: list[CartItemDetailRead] = Field(default_factory=list)
    subtotal_amount: int
    delivery_fee: int
    total_amount: int
    estimated_minutes: int | None
    updated_at: datetime

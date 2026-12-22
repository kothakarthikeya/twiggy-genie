"""Pydantic v2 schemas for orders, order items, and confirmations."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

OrderStatus = Literal[
    "pending_confirmation",
    "placed",
    "accepted",
    "confirmed",
    "preparing",
    "out_for_delivery",
    "delivered",
    "cancelled",
]
ConfirmationStatus = Literal["pending", "confirmed", "rejected", "expired"]


class OrderCreate(BaseModel):
    delivery_address: str = Field(..., min_length=5)
    delivery_lat: float | None = Field(default=None, ge=-90, le=90)
    delivery_lng: float | None = Field(default=None, ge=-180, le=180)
    special_instructions: str | None = None


class OrderPreviewRequest(BaseModel):
    delivery_address: str | None = Field(default=None, min_length=5)
    delivery_lat: float | None = Field(default=None, ge=-90, le=90)
    delivery_lng: float | None = Field(default=None, ge=-180, le=180)
    special_instructions: str | None = None


class OrderConfirmRequest(BaseModel):
    confirmation_token: str = Field(..., min_length=8, max_length=64)
    extra_confirmation: bool = False
    note: str | None = None


class OrderStatusUpdateRequest(BaseModel):
    status: Literal["accepted", "preparing", "out_for_delivery", "delivered"]


class OrderCancelRequest(BaseModel):
    reason: str | None = None


class OrderItemRead(BaseModel):
    id: UUID
    dish_id: str
    dish_name_snapshot: str
    veg_type_snapshot: str
    unit_price_snapshot: int
    quantity: int
    line_total: int

    model_config = ConfigDict(from_attributes=True)


class OrderConfirmationRead(BaseModel):
    id: UUID
    order_id: UUID
    confirmation_token: str
    requires_extra_confirmation: bool
    status: ConfirmationStatus
    confirmed_amount: int
    confirmed_address: str
    confirmation_note: str | None = None
    expires_at: datetime
    responded_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class OrderConfirmationDecision(BaseModel):
    confirmation_token: str = Field(..., min_length=8, max_length=64)
    action: Literal["confirm", "reject"]
    note: str | None = None


class OrderRead(BaseModel):
    id: UUID
    user_id: UUID
    restaurant_id: str
    cart_id: UUID | None
    status: OrderStatus
    delivery_address: str
    subtotal_amount: int
    delivery_fee: int
    total_amount: int
    estimated_minutes: int | None
    special_instructions: str | None
    items: list[OrderItemRead] = Field(default_factory=list)
    confirmation: OrderConfirmationRead | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

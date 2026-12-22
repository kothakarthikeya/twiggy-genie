"""Order, order item, and order confirmation ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, utcnow

if TYPE_CHECKING:
    from app.models.cart import Cart
    from app.models.catalog import Dish, Restaurant
    from app.models.user import User


class Order(Base):
    """Customer order. Starts in 'pending_confirmation' until explicitly confirmed."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_confirmation', 'placed', 'accepted', 'confirmed', "
            "'preparing', 'out_for_delivery', 'delivered', 'cancelled')",
            name="ck_orders_status",
        ),
        CheckConstraint(
            "delivery_lat IS NULL OR (delivery_lat >= -90 AND delivery_lat <= 90)",
            name="ck_orders_delivery_lat",
        ),
        CheckConstraint(
            "delivery_lng IS NULL OR (delivery_lng >= -180 AND delivery_lng <= 180)",
            name="ck_orders_delivery_lng",
        ),
        CheckConstraint("subtotal_amount > 0", name="ck_orders_subtotal_positive"),
        CheckConstraint("delivery_fee >= 0", name="ck_orders_delivery_fee_non_negative"),
        CheckConstraint(
            "total_amount = subtotal_amount + delivery_fee",
            name="ck_orders_total_matches",
        ),
        CheckConstraint(
            "estimated_minutes IS NULL OR estimated_minutes > 0",
            name="ck_orders_estimated_minutes_positive",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    restaurant_id: Mapped[str] = mapped_column(
        String(10),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    cart_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("carts.id", ondelete="SET NULL"),
        unique=True,
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending_confirmation"
    )
    delivery_address: Mapped[str] = mapped_column(Text, nullable=False)
    delivery_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    delivery_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    subtotal_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_fee: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_minutes: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    special_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    user: Mapped[User] = relationship(back_populates="orders")
    restaurant: Mapped[Restaurant] = relationship(back_populates="orders")
    cart: Mapped[Cart | None] = relationship(back_populates="order")
    items: Mapped[list[OrderItem]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
    )
    confirmation: Mapped[OrderConfirmation | None] = relationship(
        back_populates="order",
        uselist=False,
        cascade="all, delete-orphan",
    )


class OrderItem(Base):
    """Immutable snapshot of a dish ordered inside an Order."""

    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint("order_id", "dish_id", name="uq_order_items_order_dish"),
        CheckConstraint(
            "veg_type_snapshot IN ('veg', 'egg', 'nonveg')",
            name="ck_order_items_veg_type",
        ),
        CheckConstraint("unit_price_snapshot > 0", name="ck_order_items_unit_price_positive"),
        CheckConstraint("quantity BETWEEN 1 AND 50", name="ck_order_items_quantity"),
        CheckConstraint(
            "line_total = unit_price_snapshot * quantity",
            name="ck_order_items_line_total_matches",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dish_id: Mapped[str] = mapped_column(
        String(10),
        ForeignKey("dishes.id", ondelete="RESTRICT"),
        nullable=False,
    )
    dish_name_snapshot: Mapped[str] = mapped_column(String(160), nullable=False)
    veg_type_snapshot: Mapped[str] = mapped_column(String(10), nullable=False)
    unit_price_snapshot: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    line_total: Mapped[int] = mapped_column(Integer, nullable=False)

    order: Mapped[Order] = relationship(back_populates="items")
    dish: Mapped[Dish] = relationship(back_populates="order_items")


class OrderConfirmation(Base):
    """Explicit human confirmation gate before an order is accepted.

    Binds approval to a specific amount and delivery address so prompt injections
    cannot auto-approve orders or hijack addresses.
    """

    __tablename__ = "order_confirmations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'confirmed', 'rejected', 'expired')",
            name="ck_order_confirmations_status",
        ),
        CheckConstraint(
            "confirmed_amount > 0",
            name="ck_order_confirmations_amount_positive",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("orders.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    confirmation_token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    requires_extra_confirmation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    confirmed_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    confirmed_address: Mapped[str] = mapped_column(Text, nullable=False)
    confirmation_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    order: Mapped[Order] = relationship(back_populates="confirmation")

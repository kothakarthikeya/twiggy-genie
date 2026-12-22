"""Order preview, confirmation, placement, tracking, and cancellation endpoints."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db, utcnow
from app.models.cart import Cart
from app.models.catalog import Dish, Restaurant
from app.models.order import Order, OrderConfirmation, OrderItem
from app.models.user import User
from app.schemas.order import (
    OrderCancelRequest,
    OrderConfirmRequest,
    OrderPreviewRequest,
    OrderRead,
    OrderStatusUpdateRequest,
)
from app.services.pricing import calculate_delivery_fee, estimate_delivery_minutes
from app.services.safety import ensure_dish_safe_for_profile, ensure_restaurant_open
from app.services.security import ensure_owner, get_current_user

router = APIRouter(prefix="/api/v1/orders", tags=["orders"])

# Strict forward lifecycle: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
VALID_NEXT_STATUS: dict[str, set[str]] = {
    "placed": {"accepted"},
    "accepted": {"preparing"},
    "preparing": {"out_for_delivery"},
    "out_for_delivery": {"delivered"},
}

CANCELLABLE_STATUSES: set[str] = {"pending_confirmation", "placed", "accepted"}


def _ensure_utc(dt: datetime) -> datetime:
    """Attach UTC tzinfo when reading naive datetimes (e.g., from SQLite)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _validate_active_cart_for_order(
    db: Session,
    user: User,
) -> tuple[Cart, Restaurant, list[tuple[Dish, int]], int, int, int, int]:
    """Validate active cart items against safety & restaurant rules.

    Returns (cart, restaurant, dish_quantities, subtotal, delivery_fee, total, max_prep).
    """
    cart = db.scalar(
        select(Cart).where(Cart.user_id == user.id, Cart.status == "active")
    )
    if cart is None or not cart.items or cart.restaurant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your cart is empty. Add at least one dish before previewing an order.",
        )

    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The restaurant for your cart no longer exists.",
        )

    # Always verify open status from the database (never trust descriptions).
    ensure_restaurant_open(restaurant)

    dish_quantities: list[tuple[Dish, int]] = []
    subtotal = 0
    max_prep = 0

    for item in cart.items:
        dish = db.get(Dish, item.dish_id)
        if dish is None or not dish.is_available:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Dish '{item.dish_id}' is no longer available.",
            )
        ensure_dish_safe_for_profile(dish, user.profile)
        subtotal += dish.price * item.quantity
        max_prep = max(max_prep, dish.prep_minutes)
        dish_quantities.append((dish, item.quantity))

    delivery_fee = calculate_delivery_fee(subtotal)
    total_amount = subtotal + delivery_fee
    return cart, restaurant, dish_quantities, subtotal, delivery_fee, total_amount, max_prep


@router.post("/preview", response_model=OrderRead, status_code=status.HTTP_201_CREATED)
def preview_order(
    payload: OrderPreviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Order:
    """Create a pending_confirmation order preview and unique confirmation token.

    Never places an order automatically. Requires explicit confirmation via
    POST /api/v1/orders/confirm.
    """
    _cart, restaurant, dish_quantities, subtotal, delivery_fee, total_amount, max_prep = (
        _validate_active_cart_for_order(db, current_user)
    )

    # Address comes strictly from user input or user profile (never restaurant data).
    delivery_address = (
        payload.delivery_address.strip()
        if payload.delivery_address
        else (
            current_user.profile.default_address.strip()
            if current_user.profile and current_user.profile.default_address
            else None
        )
    )
    if not delivery_address:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Clarification required: please provide a delivery_address or save "
                "default_address in your profile before previewing an order."
            ),
        )

    delivery_lat = (
        payload.delivery_lat
        if payload.delivery_lat is not None
        else (current_user.profile.default_lat if current_user.profile else None)
    )
    delivery_lng = (
        payload.delivery_lng
        if payload.delivery_lng is not None
        else (current_user.profile.default_lng if current_user.profile else None)
    )

    eta_minutes, _, _ = estimate_delivery_minutes(
        max_prep, restaurant.lat, restaurant.lng, delivery_lat, delivery_lng
    )

    # Expire any older unconfirmed preview tokens owned by this user.
    stale_orders = db.scalars(
        select(Order).where(
            Order.user_id == current_user.id,
            Order.status == "pending_confirmation",
        )
    ).all()
    for stale in stale_orders:
        stale.status = "cancelled"
        if stale.confirmation and stale.confirmation.status == "pending":
            stale.confirmation.status = "expired"

    order = Order(
        user_id=current_user.id,
        restaurant_id=restaurant.id,
        cart_id=None,  # Linked only when order is confirmed & placed.
        status="pending_confirmation",
        delivery_address=delivery_address,
        delivery_lat=delivery_lat,
        delivery_lng=delivery_lng,
        subtotal_amount=subtotal,
        delivery_fee=delivery_fee,
        total_amount=total_amount,
        estimated_minutes=eta_minutes,
        special_instructions=payload.special_instructions,
    )
    db.add(order)
    db.flush()

    for dish, quantity in dish_quantities:
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                dish_name_snapshot=dish.name,
                veg_type_snapshot=dish.veg_type,
                unit_price_snapshot=dish.price,
                quantity=quantity,
                line_total=dish.price * quantity,
            )
        )

    requires_extra = total_amount > settings.high_value_order_threshold
    confirmation = OrderConfirmation(
        order_id=order.id,
        confirmation_token=secrets.token_urlsafe(24),
        requires_extra_confirmation=requires_extra,
        status="pending",
        confirmed_amount=total_amount,
        confirmed_address=delivery_address,
        expires_at=utcnow() + timedelta(minutes=settings.confirmation_expiry_minutes),
    )
    db.add(confirmation)

    db.commit()
    db.refresh(order)
    return order


@router.post("/confirm", response_model=OrderRead)
def confirm_and_place_order(
    payload: OrderConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Order:
    """Place an order only after validating a valid, unexpired confirmation token."""
    confirmation = db.scalar(
        select(OrderConfirmation).where(
            OrderConfirmation.confirmation_token == payload.confirmation_token
        )
    )
    if confirmation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invalid confirmation token.",
        )

    order = db.get(Order, confirmation.order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")

    ensure_owner(current_user, order.user_id, "order")

    if confirmation.status != "pending" or order.status != "pending_confirmation":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This confirmation token can no longer be used (status: '{confirmation.status}').",
        )

    now = utcnow()
    if _ensure_utc(confirmation.expires_at) < now:
        confirmation.status = "expired"
        order.status = "cancelled"
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Confirmation token has expired. Please preview your order again.",
        )

    # Re-validate live cart, open restaurant, diet, allergens, and total amount.
    cart, restaurant, _dishes, _subtotal, _fee, current_total, _prep = (
        _validate_active_cart_for_order(db, current_user)
    )
    if restaurant.id != order.restaurant_id or current_total != confirmation.confirmed_amount:
        confirmation.status = "expired"
        order.status = "cancelled"
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Your cart or prices changed since previewing. "
                "Please generate a new order preview."
            ),
        )

    # Mandatory second confirmation gate for high-value orders (> ₹2,000).
    if confirmation.requires_extra_confirmation and not payload.extra_confirmation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Additional confirmation required: order total ₹{confirmation.confirmed_amount} "
                f"exceeds ₹{settings.high_value_order_threshold}. "
                "Resubmit with extra_confirmation=true to place this order."
            ),
        )

    confirmation.status = "confirmed"
    confirmation.confirmation_note = payload.note
    confirmation.responded_at = now

    order.status = "placed"
    order.cart_id = cart.id
    cart.status = "converted"

    db.commit()
    db.refresh(order)
    return order


@router.get("", response_model=list[OrderRead])
def list_my_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Order]:
    """List only the current user's orders, newest first."""
    orders = db.scalars(
        select(Order)
        .where(Order.user_id == current_user.id)
        .order_by(Order.created_at.desc())
    ).all()
    return list(orders)


@router.get("/{order_id}", response_model=OrderRead)
def get_order(
    order_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Order:
    """Track a single order. Users can only view their own orders."""
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    ensure_owner(current_user, order.user_id, "order")
    return order


@router.patch("/{order_id}/status", response_model=OrderRead)
def advance_order_status(
    order_id: UUID,
    payload: OrderStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Order:
    """Advance order lifecycle strictly along:
    placed -> accepted -> preparing -> out_for_delivery -> delivered.
    """
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    ensure_owner(current_user, order.user_id, "order")

    allowed = VALID_NEXT_STATUS.get(order.status, set())
    if payload.status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot transition order from '{order.status}' to '{payload.status}'. "
                f"Allowed next status: {sorted(allowed) or 'none'}."
            ),
        )

    order.status = payload.status
    db.commit()
    db.refresh(order)
    return order


@router.post("/{order_id}/cancel", response_model=OrderRead)
def cancel_order(
    order_id: UUID,
    payload: OrderCancelRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Order:
    """Cancel an eligible order (pending_confirmation, placed, or accepted)."""
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    ensure_owner(current_user, order.user_id, "order")

    if order.status not in CANCELLABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Order in status '{order.status}' can no longer be cancelled."
            ),
        )

    order.status = "cancelled"
    if order.confirmation and order.confirmation.status == "pending":
        order.confirmation.status = "rejected"
        order.confirmation.confirmation_note = (
            payload.reason if payload and payload.reason else "Cancelled by user."
        )
        order.confirmation.responded_at = utcnow()

    db.commit()
    db.refresh(order)
    return order

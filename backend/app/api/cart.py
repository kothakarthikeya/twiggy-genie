"""Shopping cart API endpoints with diet, allergen, and open-restaurant checks."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.cart import Cart, CartItem
from app.models.catalog import Dish, Restaurant
from app.models.user import User
from app.schemas.cart import CartDetailRead, CartItemCreate, CartItemDetailRead, CartItemUpdate
from app.services.pricing import calculate_delivery_fee, estimate_delivery_minutes
from app.services.safety import ensure_dish_safe_for_profile, ensure_restaurant_open
from app.services.security import get_current_user

router = APIRouter(prefix="/api/v1/cart", tags=["cart"])


def get_or_create_active_cart(db: Session, user_id) -> Cart:
    """Fetch the user's active cart or create an empty one."""
    cart = db.scalar(
        select(Cart).where(Cart.user_id == user_id, Cart.status == "active")
    )
    if cart is None:
        cart = Cart(user_id=user_id, status="active")
        db.add(cart)
        db.flush()
    return cart


def build_cart_response(db: Session, cart: Cart, user: User) -> CartDetailRead:
    """Build a CartDetailRead using live dish prices, fees, and ETA."""
    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    item_reads: list[CartItemDetailRead] = []
    subtotal = 0
    max_prep = 0

    for item in cart.items:
        dish = db.get(Dish, item.dish_id)
        if dish is None:
            continue
        # Always compute pricing from current DB dish price so stale prices cannot leak.
        line_total = dish.price * item.quantity
        subtotal += line_total
        max_prep = max(max_prep, dish.prep_minutes)
        item_reads.append(
            CartItemDetailRead(
                id=item.id,
                dish_id=item.dish_id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=list(dish.allergens),
                prep_minutes=dish.prep_minutes,
                quantity=item.quantity,
                unit_price=dish.price,
                line_total=line_total,
            )
        )

    delivery_fee = calculate_delivery_fee(subtotal)
    total_amount = subtotal + delivery_fee
    estimated_minutes: int | None = None

    if restaurant is not None and item_reads:
        user_lat = user.profile.default_lat if user.profile else None
        user_lng = user.profile.default_lng if user.profile else None
        estimated_minutes, _, _ = estimate_delivery_minutes(
            max_prep, restaurant.lat, restaurant.lng, user_lat, user_lng
        )

    return CartDetailRead(
        id=cart.id,
        user_id=cart.user_id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=restaurant.name if restaurant else None,
        restaurant_is_open=restaurant.is_open if restaurant else None,
        status=cart.status,
        items=item_reads,
        subtotal_amount=subtotal,
        delivery_fee=delivery_fee,
        total_amount=total_amount,
        estimated_minutes=estimated_minutes,
        updated_at=cart.updated_at,
    )


@router.get("", response_model=CartDetailRead)
def view_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartDetailRead:
    """View the current user's active cart with subtotal, delivery fee, and total."""
    cart = get_or_create_active_cart(db, current_user.id)
    db.commit()
    db.refresh(cart)
    return build_cart_response(db, cart, current_user)


@router.post("/items", response_model=CartDetailRead, status_code=status.HTTP_201_CREATED)
def add_item_to_cart(
    payload: CartItemCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartDetailRead:
    """Add a dish to the active cart after verifying safety and restaurant rules."""
    dish = db.get(Dish, payload.dish_id)
    if dish is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dish '{payload.dish_id}' not found.",
        )
    if not dish.is_available:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Dish '{dish.name}' ({dish.id}) is currently unavailable.",
        )

    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Restaurant for this dish was not found.",
        )

    # Mandatory safety & availability checks.
    ensure_restaurant_open(restaurant)
    ensure_dish_safe_for_profile(dish, current_user.profile)

    cart = get_or_create_active_cart(db, current_user.id)

    # Single-restaurant cart enforcement.
    if cart.restaurant_id is not None and cart.restaurant_id != restaurant.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Your cart already has items from restaurant '{cart.restaurant_id}'. "
                "Remove existing items before adding dishes from another restaurant."
            ),
        )

    cart.restaurant_id = restaurant.id

    existing_item = db.scalar(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish.id)
    )
    if existing_item is not None:
        new_quantity = existing_item.quantity + payload.quantity
        if new_quantity > 50:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Maximum quantity per dish in a cart is 50.",
            )
        existing_item.quantity = new_quantity
        existing_item.unit_price = dish.price
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=payload.quantity,
                unit_price=dish.price,
            )
        )

    db.commit()
    db.refresh(cart)
    return build_cart_response(db, cart, current_user)


@router.patch("/items/{dish_id}", response_model=CartDetailRead)
def update_cart_item_quantity(
    dish_id: str,
    payload: CartItemUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartDetailRead:
    """Update the quantity of an existing dish in the user's active cart."""
    cart = db.scalar(
        select(Cart).where(Cart.user_id == current_user.id, Cart.status == "active")
    )
    if cart is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active cart not found.")

    item = db.scalar(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id)
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dish '{dish_id}' is not in your cart.",
        )

    dish = db.get(Dish, dish_id)
    if dish is not None:
        item.unit_price = dish.price
    item.quantity = payload.quantity

    db.commit()
    db.refresh(cart)
    return build_cart_response(db, cart, current_user)


@router.delete("/items/{dish_id}", response_model=CartDetailRead)
def remove_cart_item(
    dish_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartDetailRead:
    """Remove a dish from the active cart; resets restaurant_id if cart becomes empty."""
    cart = db.scalar(
        select(Cart).where(Cart.user_id == current_user.id, Cart.status == "active")
    )
    if cart is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active cart not found.")

    item = db.scalar(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id)
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dish '{dish_id}' is not in your cart.",
        )

    db.delete(item)
    db.flush()

    remaining = db.scalars(select(CartItem).where(CartItem.cart_id == cart.id)).all()
    if not remaining:
        cart.restaurant_id = None

    db.commit()
    db.refresh(cart)
    return build_cart_response(db, cart, current_user)

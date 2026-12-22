"""Restaurant search, details, and menu retrieval API endpoints."""

from __future__ import annotations

import math
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.catalog import Dish, Restaurant
from app.schemas.catalog import (
    DishRead,
    MenuResponse,
    RestaurantDetailRead,
    RestaurantSearchRead,
    VegType,
)
from app.services.pricing import estimate_delivery_minutes
from app.services.safety import normalize_allergens

router = APIRouter(prefix="/api/v1/restaurants", tags=["restaurants"])


def _compute_restaurant_metrics(
    db: Session,
    restaurant_id: str,
) -> dict[str, int | bool | None]:
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id)).all()
    if not dishes:
        return {
            "dish_count": 0,
            "veg_dish_count": 0,
            "jain_dish_count": 0,
            "avg_prep_minutes": 20,
            "min_dish_price": None,
            "max_dish_price": None,
            "has_veg_options": False,
        }

    veg_count = sum(1 for d in dishes if d.veg_type == "veg")
    jain_count = sum(1 for d in dishes if d.veg_type == "veg" and d.jain_friendly)
    avg_prep = math.ceil(sum(d.prep_minutes for d in dishes) / len(dishes))
    prices = [d.price for d in dishes]
    return {
        "dish_count": len(dishes),
        "veg_dish_count": veg_count,
        "jain_dish_count": jain_count,
        "avg_prep_minutes": avg_prep,
        "min_dish_price": min(prices),
        "max_dish_price": max(prices),
        "has_veg_options": veg_count > 0,
    }


@router.get("", response_model=list[RestaurantSearchRead])
def search_restaurants(
    city: str | None = Query(default=None, description="Filter by city (case-insensitive)."),
    cuisine: str | None = Query(default=None, description="Filter by cuisine (case-insensitive)."),
    veg_only: bool = Query(
        default=False, description="Only return restaurants with vegetarian dishes."
    ),
    jain_only: bool = Query(
        default=False, description="Only return restaurants with Jain-friendly dishes."
    ),
    max_price_band: int | None = Query(default=None, ge=1, le=4),
    max_dish_price: int | None = Query(
        default=None, gt=0, description="Require at least one dish at or below this price (INR)."
    ),
    min_rating: Decimal | None = Query(default=None, ge=0, le=5),
    open_only: bool = Query(
        default=False, description="Set true to hide closed restaurants."
    ),
    user_lat: float | None = Query(default=None, ge=-90, le=90),
    user_lng: float | None = Query(default=None, ge=-180, le=180),
    limit: int = Query(default=50, ge=1, le=120),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[RestaurantSearchRead]:
    """Search restaurants with cuisine, diet, price, rating filters and ETA."""
    stmt = select(Restaurant)

    if city:
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())
    if cuisine:
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    if max_price_band is not None:
        stmt = stmt.where(Restaurant.price_band <= max_price_band)
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))

    if veg_only or jain_only or max_dish_price is not None:
        dish_filter = select(Dish.restaurant_id)
        if veg_only:
            dish_filter = dish_filter.where(Dish.veg_type == "veg")
        if jain_only:
            dish_filter = dish_filter.where(Dish.veg_type == "veg", Dish.jain_friendly.is_(True))
        if max_dish_price is not None:
            dish_filter = dish_filter.where(Dish.price <= max_dish_price)
        stmt = stmt.where(Restaurant.id.in_(dish_filter))

    stmt = stmt.order_by(Restaurant.rating.desc(), Restaurant.id.asc()).offset(offset).limit(limit)
    restaurants = db.scalars(stmt).all()

    results: list[RestaurantSearchRead] = []
    for rest in restaurants:
        metrics = _compute_restaurant_metrics(db, rest.id)
        avg_prep = int(metrics["avg_prep_minutes"] or 20)
        total_eta, travel_minutes, eta_source = estimate_delivery_minutes(
            avg_prep, rest.lat, rest.lng, user_lat, user_lng
        )
        results.append(
            RestaurantSearchRead(
                id=rest.id,
                name=rest.name,
                city=rest.city,
                cuisine=rest.cuisine,
                description=rest.description,
                lat=rest.lat,
                lng=rest.lng,
                rating=rest.rating,
                open_hours=rest.open_hours,
                is_open=rest.is_open,
                price_band=rest.price_band,
                can_accept_orders=rest.is_open,
                has_veg_options=bool(metrics["has_veg_options"]),
                avg_prep_minutes=avg_prep,
                estimated_travel_minutes=travel_minutes,
                estimated_delivery_minutes=total_eta,
                eta_source=eta_source,
            )
        )
    return results


@router.get("/{restaurant_id}", response_model=RestaurantDetailRead)
def get_restaurant_details(
    restaurant_id: str,
    user_lat: float | None = Query(default=None, ge=-90, le=90),
    user_lng: float | None = Query(default=None, ge=-180, le=180),
    db: Session = Depends(get_db),
) -> RestaurantDetailRead:
    """Return full details, menu summary, and estimated delivery time for one restaurant."""
    rest = db.get(Restaurant, restaurant_id)
    if rest is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant '{restaurant_id}' not found.",
        )

    metrics = _compute_restaurant_metrics(db, rest.id)
    avg_prep = int(metrics["avg_prep_minutes"] or 20)
    total_eta, travel_minutes, eta_source = estimate_delivery_minutes(
        avg_prep, rest.lat, rest.lng, user_lat, user_lng
    )
    return RestaurantDetailRead(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        description=rest.description,
        lat=rest.lat,
        lng=rest.lng,
        rating=rest.rating,
        open_hours=rest.open_hours,
        is_open=rest.is_open,
        price_band=rest.price_band,
        can_accept_orders=rest.is_open,
        has_veg_options=bool(metrics["has_veg_options"]),
        avg_prep_minutes=avg_prep,
        estimated_travel_minutes=travel_minutes,
        estimated_delivery_minutes=total_eta,
        eta_source=eta_source,
        dish_count=int(metrics["dish_count"] or 0),
        veg_dish_count=int(metrics["veg_dish_count"] or 0),
        jain_dish_count=int(metrics["jain_dish_count"] or 0),
        min_dish_price=metrics["min_dish_price"],  # type: ignore[arg-type]
        max_dish_price=metrics["max_dish_price"],  # type: ignore[arg-type]
    )


@router.get("/{restaurant_id}/menu", response_model=MenuResponse)
def get_restaurant_menu(
    restaurant_id: str,
    veg_type: VegType | None = Query(default=None, description="veg, egg, or nonveg."),
    jain_only: bool = Query(default=False),
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, gt=0),
    exclude_allergens: str | None = Query(
        default=None,
        description="Comma-separated allergens to exclude, e.g. 'peanut,dairy'.",
    ),
    search: str | None = Query(default=None, description="Substring match on dish name."),
    available_only: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> MenuResponse:
    """Return a restaurant's menu with optional dietary, price, and allergen filters."""
    rest = db.get(Restaurant, restaurant_id)
    if rest is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant '{restaurant_id}' not found.",
        )

    stmt = select(Dish).where(Dish.restaurant_id == restaurant_id)
    if available_only:
        stmt = stmt.where(Dish.is_available.is_(True))
    if veg_type is not None:
        stmt = stmt.where(Dish.veg_type == veg_type)
    if jain_only:
        stmt = stmt.where(Dish.veg_type == "veg", Dish.jain_friendly.is_(True))
    if min_price is not None:
        stmt = stmt.where(Dish.price >= min_price)
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)
    if search:
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(func.lower(Dish.name).like(pattern))

    stmt = stmt.order_by(Dish.id.asc())
    dishes = list(db.scalars(stmt).all())

    # Portable Python allergen filter (works identically on PostgreSQL and SQLite).
    if exclude_allergens:
        blocked = set(normalize_allergens(exclude_allergens.split(",")))
        if blocked:
            dishes = [
                d for d in dishes if not (blocked & set(normalize_allergens(d.allergens)))
            ]

    return MenuResponse(
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        is_open=rest.is_open,
        can_accept_orders=rest.is_open,
        total_dishes=len(dishes),
        dishes=[DishRead.model_validate(d) for d in dishes],
    )

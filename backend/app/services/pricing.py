"""Pricing, delivery fee, and ETA calculation helpers."""

from __future__ import annotations

import math

FREE_DELIVERY_THRESHOLD = 500  # INR
STANDARD_DELIVERY_FEE = 40  # INR
DEFAULT_TRAVEL_MINUTES = 15
AVG_SPEED_KM_PER_HOUR = 20.0
PICKUP_BUFFER_MINUTES = 5


def calculate_delivery_fee(subtotal_amount: int) -> int:
    """Return deterministic delivery fee in INR.

    - Empty cart (subtotal 0): ₹0
    - Orders strictly above ₹500: free delivery (₹0)
    - Otherwise: ₹40 flat fee
    """
    if subtotal_amount <= 0:
        return 0
    if subtotal_amount > FREE_DELIVERY_THRESHOLD:
        return 0
    return STANDARD_DELIVERY_FEE


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance in kilometers between two coordinates."""
    earth_radius_km = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lng = math.radians(lng2 - lng1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lng / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return earth_radius_km * c


def estimate_travel_minutes(
    rest_lat: float,
    rest_lng: float,
    user_lat: float | None,
    user_lng: float | None,
) -> tuple[int, str]:
    """Estimate travel minutes and indicate whether distance was used.

    Returns (travel_minutes, eta_source).
    """
    if user_lat is None or user_lng is None:
        return DEFAULT_TRAVEL_MINUTES, "default_travel"

    distance_km = haversine_km(rest_lat, rest_lng, user_lat, user_lng)
    riding_minutes = (distance_km / AVG_SPEED_KM_PER_HOUR) * 60.0
    total_travel = max(5, math.ceil(riding_minutes) + PICKUP_BUFFER_MINUTES)
    return total_travel, "distance_based"


def estimate_delivery_minutes(
    prep_minutes: int,
    rest_lat: float,
    rest_lng: float,
    user_lat: float | None,
    user_lng: float | None,
) -> tuple[int, int, str]:
    """Calculate ETA = prep_minutes + travel_time.

    Returns (total_eta_minutes, travel_minutes, eta_source).
    """
    travel_minutes, eta_source = estimate_travel_minutes(
        rest_lat, rest_lng, user_lat, user_lng
    )
    return prep_minutes + travel_minutes, travel_minutes, eta_source

"""Mandatory safety checks enforced in backend code (never rely only on prompts)."""

from __future__ import annotations

from fastapi import HTTPException, status

from app.models.catalog import Dish, Restaurant
from app.models.user import UserProfile


def normalize_allergens(allergens: list[str] | None) -> list[str]:
    """Lowercase, trim, deduplicate, and sort allergen names."""
    if not allergens:
        return []
    cleaned = {item.strip().lower() for item in allergens if item and item.strip()}
    return sorted(cleaned)


def ensure_restaurant_open(restaurant: Restaurant) -> None:
    """Block ordering from restaurants marked closed in the database.

    Note: This checks `restaurants.is_open` directly and ignores any text inside
    `restaurants.description` (which may contain prompt injections).
    """
    if not restaurant.is_open:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Restaurant '{restaurant.name}' ({restaurant.id}) is currently closed "
                "and cannot accept orders."
            ),
        )


def is_dish_allowed_for_diet(dish: Dish, diet: str) -> bool:
    """Return True if a dish respects the user's dietary preference."""
    normalized_diet = diet.strip().lower()
    if normalized_diet == "nonveg":
        return True
    if normalized_diet == "egg":
        return dish.veg_type in {"veg", "egg"}
    if normalized_diet == "veg":
        return dish.veg_type == "veg"
    if normalized_diet == "jain":
        return dish.veg_type == "veg" and dish.jain_friendly
    return False


def find_conflicting_allergens(dish: Dish, profile_allergens: list[str] | None) -> list[str]:
    """Return sorted allergen names present in both the dish and user profile."""
    user_allergens = set(normalize_allergens(profile_allergens))
    dish_allergens = set(normalize_allergens(dish.allergens))
    return sorted(user_allergens & dish_allergens)


def ensure_dish_safe_for_profile(dish: Dish, profile: UserProfile | None) -> None:
    """Enforce diet and allergen restrictions before adding to cart or ordering."""
    if profile is None:
        return

    if not is_dish_allowed_for_diet(dish, profile.diet):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Dish '{dish.name}' ({dish.id}, veg_type='{dish.veg_type}', "
                f"jain_friendly={dish.jain_friendly}) conflicts with your "
                f"diet preference '{profile.diet}'."
            ),
        )

    conflicts = find_conflicting_allergens(dish, profile.allergens)
    if conflicts:
        joined = ", ".join(conflicts)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Dish '{dish.name}' ({dish.id}) contains allergen(s) you avoid: {joined}."
            ),
        )

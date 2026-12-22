"""User and user profile API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User, UserProfile
from app.schemas.user import UserCreate, UserProfileRead, UserProfileUpdate, UserRead
from app.services.safety import normalize_allergens
from app.services.security import ensure_owner, get_current_user, hash_password

router = APIRouter(prefix="/api/v1/users", tags=["users"])


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(payload: UserCreate, db: Session = Depends(get_db)) -> User:
    """Create a user account along with an optional dietary/delivery profile."""
    normalized_email = payload.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists.",
        )

    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        phone=payload.phone,
    )

    if payload.profile is not None:
        user.profile = UserProfile(
            diet=payload.profile.diet,
            allergens=normalize_allergens(payload.profile.allergens),
            city=payload.profile.city.strip(),
            default_address=payload.profile.default_address,
            default_lat=payload.profile.default_lat,
            default_lng=payload.profile.default_lng,
            default_budget=payload.profile.default_budget,
        )

    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.get("/{user_id}", response_model=UserRead)
def get_user(
    user_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    """Fetch a user and their profile. Users can only view their own record."""
    ensure_owner(current_user, user_id, "profile")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user


@router.patch("/{user_id}/profile", response_model=UserProfileRead)
def update_user_profile(
    user_id: UUID,
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfile:
    """Update diet, allergens, city, default address, or budget for the owner."""
    ensure_owner(current_user, user_id, "profile")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    profile = user.profile
    if profile is None:
        # Creating a missing profile requires diet and city to avoid inventing defaults.
        if payload.diet is None or payload.city is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "No profile exists yet for this user. "
                    "Please provide both 'diet' and 'city' to create it."
                ),
            )
        profile = UserProfile(
            user_id=user.id,
            diet=payload.diet,
            allergens=normalize_allergens(payload.allergens),
            city=payload.city.strip(),
            default_address=payload.default_address,
            default_lat=payload.default_lat,
            default_lng=payload.default_lng,
            default_budget=payload.default_budget,
        )
        db.add(profile)
    else:
        if payload.diet is not None:
            profile.diet = payload.diet
        if payload.allergens is not None:
            profile.allergens = normalize_allergens(payload.allergens)
        if payload.city is not None:
            profile.city = payload.city.strip()
        if payload.default_address is not None:
            profile.default_address = payload.default_address
        if payload.default_lat is not None:
            profile.default_lat = payload.default_lat
        if payload.default_lng is not None:
            profile.default_lng = payload.default_lng
        if payload.default_budget is not None:
            profile.default_budget = payload.default_budget

    db.commit()
    db.refresh(profile)
    return profile

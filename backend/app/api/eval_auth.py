"""Evaluation token endpoint: creates a fresh user + profile and returns a bearer token."""

from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User, UserProfile
from app.schemas.user import DietType
from app.services.safety import normalize_allergens
from app.services.security import create_access_token, hash_password

router = APIRouter(prefix="/api/eval", tags=["eval"])


class EvalTokenRequest(BaseModel):
    """Profile payload accepted by POST /api/eval/token."""

    diet: DietType
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(..., min_length=1, max_length=80)
    budget: int | None = Field(default=None, gt=0)
    default_address: str | None = None
    default_lat: float | None = Field(default=None, ge=-90, le=90)
    default_lng: float | None = Field(default=None, ge=-180, le=180)


class EvalTokenResponse(BaseModel):
    """Bearer token response for MCP and API evaluation requests."""

    token: str


def create_eval_user_and_token(db: Session, payload: EvalTokenRequest) -> str:
    """Shared service helper used by both backend and MCP server."""
    unique_suffix = uuid.uuid4().hex
    user = User(
        email=f"eval-{unique_suffix}@twiggy.local",
        full_name=f"Eval User {unique_suffix[:8]}",
        password_hash=hash_password(secrets.token_urlsafe(24)),
        is_active=True,
    )
    user.profile = UserProfile(
        diet=payload.diet,
        allergens=normalize_allergens(payload.allergens),
        city=payload.city.strip(),
        default_address=payload.default_address,
        default_lat=payload.default_lat,
        default_lng=payload.default_lng,
        default_budget=payload.budget,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token, _expires_at = create_access_token(user.id)
    return token


@router.post("/token", response_model=EvalTokenResponse, status_code=status.HTTP_201_CREATED)
def issue_eval_token(
    payload: EvalTokenRequest,
    db: Session = Depends(get_db),
) -> EvalTokenResponse:
    """Create a fresh evaluation user with the given profile and return a bearer token."""
    token = create_eval_user_and_token(db, payload)
    return EvalTokenResponse(token=token)

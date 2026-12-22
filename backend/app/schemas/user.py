"""Pydantic v2 schemas for users and user profiles."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

DietType = Literal["veg", "egg", "nonveg", "jain"]


class UserProfileBase(BaseModel):
    diet: DietType
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(..., min_length=1, max_length=80)
    default_address: str | None = None
    default_lat: float | None = Field(default=None, ge=-90, le=90)
    default_lng: float | None = Field(default=None, ge=-180, le=180)
    default_budget: int | None = Field(default=None, gt=0)


class UserProfileCreate(UserProfileBase):
    pass


class UserProfileUpdate(BaseModel):
    diet: DietType | None = None
    allergens: list[str] | None = None
    city: str | None = Field(default=None, min_length=1, max_length=80)
    default_address: str | None = None
    default_lat: float | None = Field(default=None, ge=-90, le=90)
    default_lng: float | None = Field(default=None, ge=-180, le=180)
    default_budget: int | None = Field(default=None, gt=0)


class UserProfileRead(UserProfileBase):
    id: UUID
    user_id: UUID
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    phone: str | None = Field(default=None, max_length=20)
    profile: UserProfileCreate | None = None


class UserRead(BaseModel):
    id: UUID
    email: EmailStr
    full_name: str
    phone: str | None
    is_active: bool
    created_at: datetime
    profile: UserProfileRead | None = None

    model_config = ConfigDict(from_attributes=True)

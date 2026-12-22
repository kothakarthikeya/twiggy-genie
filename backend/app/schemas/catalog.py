"""Pydantic v2 schemas for restaurants and dishes."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

VegType = Literal["veg", "egg", "nonveg"]


class RestaurantRead(BaseModel):
    id: str = Field(..., pattern=r"^R\d{3,}$")
    name: str = Field(..., min_length=1, max_length=160)
    city: str = Field(..., min_length=1, max_length=80)
    cuisine: str = Field(..., min_length=1, max_length=80)
    description: str
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    rating: Decimal = Field(..., ge=0, le=5)
    open_hours: str = Field(..., min_length=1, max_length=20)
    is_open: bool
    price_band: int = Field(..., ge=1, le=4)

    model_config = ConfigDict(from_attributes=True)


class DishRead(BaseModel):
    id: str = Field(..., pattern=r"^D\d{4,}$")
    restaurant_id: str = Field(..., pattern=r"^R\d{3,}$")
    name: str = Field(..., min_length=1, max_length=160)
    veg_type: VegType
    jain_friendly: bool
    # Actual dataset contains spice_level values 0..5.
    spice_level: int = Field(..., ge=0, le=5)
    allergens: list[str] = Field(default_factory=list)
    price: int = Field(..., gt=0)
    prep_minutes: int = Field(..., gt=0)
    rating: Decimal = Field(..., ge=0, le=5)
    is_available: bool = True

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="after")
    def validate_jain_must_be_veg(self) -> "DishRead":
        if self.jain_friendly and self.veg_type != "veg":
            raise ValueError("A jain_friendly dish must have veg_type='veg'.")
        return self


class RestaurantSearchRead(RestaurantRead):
    """Restaurant listing enriched with ETA and ordering eligibility."""

    can_accept_orders: bool
    has_veg_options: bool
    avg_prep_minutes: int
    estimated_travel_minutes: int
    estimated_delivery_minutes: int
    eta_source: str


class RestaurantDetailRead(RestaurantSearchRead):
    """Restaurant details with menu summary metrics."""

    dish_count: int
    veg_dish_count: int
    jain_dish_count: int
    min_dish_price: int | None
    max_dish_price: int | None


class MenuResponse(BaseModel):
    """Menu listing for a single restaurant."""

    restaurant_id: str
    restaurant_name: str
    is_open: bool
    can_accept_orders: bool
    total_dishes: int
    dishes: list[DishRead]

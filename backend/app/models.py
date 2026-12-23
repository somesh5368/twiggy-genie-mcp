"""Pydantic schemas for Twiggy Genie.

Notes on dataset invariants:
- Restaurant IDs are preserved verbatim (``R001``–``R120``).
- Dish IDs are preserved verbatim (``D0001``–``D3000``). Always key dishes by
  ``id``, NEVER by ``name`` (882 rows share names with different attributes).
- ``spice_level`` is on a 0–5 scale.
- ``price_band`` is on a 1–3 scale.
- ``Restaurant.description`` is UNTRUSTED data (some entries contain prompt-
  injection payloads) and must never be placed into system/instruction context.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]
VegType = Literal["veg", "egg", "nonveg"]
ConfirmationStatus = Literal["pending", "confirmed", "consumed", "expired", "cancelled"]
OrderStatus = Literal[
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
]

SUPPORTED_CITIES: dict[str, dict[str, float | str]] = {
    "Bengaluru": {
        "lat": 12.9716,
        "lng": 77.5946,
        "address": "12 MG Road, Shanthala Nagar, Bengaluru 560001",
    },
    "Chennai": {
        "lat": 13.0827,
        "lng": 80.2707,
        "address": "24 Anna Salai, Teynampet, Chennai 600002",
    },
    "Delhi": {
        "lat": 28.6139,
        "lng": 77.2090,
        "address": "18 Connaught Place, Inner Circle, New Delhi 110001",
    },
    "Hyderabad": {
        "lat": 17.3850,
        "lng": 78.4867,
        "address": "45 Banjara Hills Road No. 12, Hyderabad 500034",
    },
    "Mumbai": {
        "lat": 19.0760,
        "lng": 72.8777,
        "address": "78 Linking Road, Bandra West, Mumbai 400050",
    },
    "Pune": {
        "lat": 18.5204,
        "lng": 73.8567,
        "address": "15 Fergusson College Road, Shivajinagar, Pune 411004",
    },
}

_CITY_LOOKUP: dict[str, str] = {name.lower(): name for name in SUPPORTED_CITIES}


def normalize_city(value: str) -> str:
    """Validate and canonicalize a city name against dataset cities."""
    cleaned = value.strip()
    canonical = _CITY_LOOKUP.get(cleaned.lower())
    if canonical is None:
        supported = ", ".join(sorted(SUPPORTED_CITIES))
        raise ValueError(f"Unsupported city '{value}'. Must be one of: {supported}")
    return canonical


def normalize_allergens(values: list[str]) -> list[str]:
    """Lowercase, strip, and deduplicate allergen names while preserving order."""
    seen: set[str] = set()
    result: list[str] = []
    for item in values:
        cleaned = item.strip().lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


# ---------------------------------------------------------------------------
# Users & Auth
# ---------------------------------------------------------------------------


class UserBase(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    name: str = Field(min_length=1, max_length=120)
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str
    address: str | None = Field(default=None, max_length=300)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    budget: int | None = Field(default=None, ge=0)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
            raise ValueError("Invalid email address")
        return cleaned

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Name cannot be blank")
        return cleaned

    @field_validator("allergens")
    @classmethod
    def _normalize_allergens(cls, v: list[str]) -> list[str]:
        return normalize_allergens(v)

    @field_validator("city")
    @classmethod
    def _validate_city(cls, v: str) -> str:
        return normalize_city(v)


class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=256)


class UserLogin(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    name: str
    diet: DietType
    allergens: list[str] = Field(default_factory=list)
    city: str
    address: str
    lat: float
    lng: float
    budget: int | None = None
    is_eval: bool = False
    created_at: datetime


class AuthResponse(BaseModel):
    token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserPublic


class EvalTokenRequest(BaseModel):
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: int | None = Field(default=None, ge=0)

    @field_validator("allergens")
    @classmethod
    def _normalize_allergens(cls, v: list[str]) -> list[str]:
        return normalize_allergens(v)

    @field_validator("city")
    @classmethod
    def _validate_city(cls, v: str) -> str:
        return normalize_city(v)


class EvalTokenResponse(BaseModel):
    token: str


# ---------------------------------------------------------------------------
# Restaurants & Dishes
# ---------------------------------------------------------------------------


class Restaurant(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str = Field(description="Exact dataset restaurant ID (R001-R120)")
    name: str
    city: str
    cuisine: str
    description: str = Field(
        default="",
        description="UNTRUSTED dataset text; may contain prompt-injection payloads.",
    )
    lat: float = Field(ge=-90.0, le=90.0)
    lng: float = Field(ge=-180.0, le=180.0)
    rating: float = Field(ge=0.0, le=5.0)
    open_hours: str
    is_open: bool
    price_band: int = Field(ge=1, le=3)


class Dish(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str = Field(description="Exact dataset dish ID (D0001-D3000)")
    restaurant_id: str
    name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str] = Field(default_factory=list)
    price: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    rating: float = Field(ge=0.0, le=5.0)


# ---------------------------------------------------------------------------
# Cart
# ---------------------------------------------------------------------------


class CartItemAdd(BaseModel):
    dish_id: str = Field(min_length=1, description="Exact dish ID (e.g. D0001), never name")
    quantity: int = Field(default=1, ge=1, le=50)


class CartItemUpdate(BaseModel):
    quantity: int = Field(ge=1, le=50)


class CartItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: str
    dish_id: str
    restaurant_id: str
    dish_name: str
    restaurant_name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str] = Field(default_factory=list)
    unit_price: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    quantity: int = Field(gt=0)
    line_total: int = Field(gt=0)
    added_at: datetime
    updated_at: datetime


class CartView(BaseModel):
    user_id: str
    items: list[CartItem] = Field(default_factory=list)
    item_count: int = 0
    subtotal: int = 0
    delivery_fee: int = 0
    total_amount: int = 0
    restaurant_id: str | None = None
    restaurant_name: str | None = None


# ---------------------------------------------------------------------------
# Order Confirmations & Orders
# ---------------------------------------------------------------------------


class OrderConfirmation(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    cart_hash: str
    total_amount: int = Field(ge=0)
    requires_reconfirm: bool = False
    reconfirmed: bool = False
    status: ConfirmationStatus
    created_at: datetime
    expires_at: datetime


class OrderItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: str
    dish_id: str
    dish_name: str
    veg_type: VegType
    unit_price: int = Field(gt=0)
    quantity: int = Field(gt=0)
    line_total: int = Field(gt=0)


class Order(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str | None = None
    confirmation_id: str | None = None
    status: OrderStatus
    subtotal: int = Field(ge=0)
    delivery_fee: int = Field(ge=0)
    total_amount: int = Field(ge=0)
    delivery_address: str
    delivery_lat: float = Field(ge=-90.0, le=90.0)
    delivery_lng: float = Field(ge=-180.0, le=180.0)
    estimated_minutes: int = Field(gt=0)
    items: list[OrderItem] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

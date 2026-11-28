"""Pydantic schemas: validate data at the boundary, before it can reach the database."""
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class Availability(str, Enum):
    IN_STOCK = "in_stock"
    OUT_OF_STOCK = "out_of_stock"
    DISCONTINUED = "discontinued"


ProductId = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9][A-Z0-9_-]{2,31}$")
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Brand = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Category = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=64)
]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Feature = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Price = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
Rating = Annotated[Decimal, Field(ge=0, le=5, max_digits=3, decimal_places=2)]


class ProductCreate(BaseModel):
    # forbid: a typo like "pricee" is an error, not silently ignored.
    # use_enum_values + validate_default: availability is stored as a plain string.
    model_config = ConfigDict(extra="forbid", use_enum_values=True, validate_default=True)

    product_id: ProductId
    name: Name
    description: Description
    category: Category
    brand: Brand
    price: Price
    specifications: dict[str, Any] = Field(default_factory=dict)
    features: list[Feature] = Field(default_factory=list, max_length=50)
    rating: Rating | None = None
    rating_count: int = Field(default=0, ge=0)
    availability: Availability = Availability.IN_STOCK

    @model_validator(mode="after")
    def _rating_requires_reviews(self) -> "ProductCreate":
        if self.rating is not None and self.rating_count == 0:
            raise ValueError("rating_count must be greater than 0 when a rating is provided")
        return self


# Fields that are NOT NULL in the database: an explicit null in a PATCH must be rejected.
_NON_NULLABLE = {
    "name", "description", "category", "brand", "price",
    "specifications", "features", "rating_count", "availability",
}  # fmt: skip


class ProductUpdate(BaseModel):
    """Partial update. Only fields that are explicitly sent are changed.

    product_id is intentionally absent (and extra='forbid'): the business key is immutable.
    """

    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    name: Name | None = None
    description: Description | None = None
    category: Category | None = None
    brand: Brand | None = None
    price: Price | None = None
    specifications: dict[str, Any] | None = None
    features: list[Feature] | None = Field(default=None, max_length=50)
    rating: Rating | None = None  # may be sent as null to clear the rating
    rating_count: int | None = Field(default=None, ge=0)
    availability: Availability | None = None

    @model_validator(mode="after")
    def _validate_patch(self) -> "ProductUpdate":
        null_fields = sorted(f for f in self.model_fields_set & _NON_NULLABLE if getattr(self, f) is None)
        if null_fields:
            raise ValueError(f"these fields cannot be null: {', '.join(null_fields)}")
        sent = self.model_fields_set
        if {"rating", "rating_count"} <= sent and self.rating is not None and self.rating_count == 0:
            raise ValueError("rating_count must be greater than 0 when a rating is provided")
        return self


class ProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: str
    name: str
    description: str
    category: str
    brand: str
    price: Decimal
    specifications: dict[str, Any]
    features: list[str]
    rating: Decimal | None
    rating_count: int
    availability: Availability
    created_at: datetime
    updated_at: datetime

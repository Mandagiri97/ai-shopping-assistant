"""The products table. PostgreSQL is the source of truth for everything about a product."""
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

AVAILABILITY_VALUES = ("in_stock", "out_of_stock", "discontinued")


class Product(Base):
    __tablename__ = "products"

    product_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(64))
    brand: Mapped[str] = mapped_column(String(64))
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))  # INR
    specifications: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )
    features: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("ARRAY[]::text[]")
    )
    rating: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))  # NULL = not yet rated
    rating_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    availability: Mapped[str] = mapped_column(String(16), server_default=text("'in_stock'"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        # clock_timestamp() = real wall-clock time. now() would return the *transaction start*,
        # so an update in the same transaction as the insert would look like nothing changed.
        onupdate=func.clock_timestamp(),
    )

    __table_args__ = (
        UniqueConstraint("brand", "name", name="brand_name"),
        CheckConstraint("product_id ~ '^[A-Z0-9][A-Z0-9_-]{2,31}$'", name="product_id_format"),
        CheckConstraint("length(btrim(name)) > 0", name="name_not_blank"),
        CheckConstraint("length(btrim(description)) > 0", name="description_not_blank"),
        CheckConstraint("length(btrim(brand)) > 0", name="brand_not_blank"),
        CheckConstraint(
            "length(btrim(category)) > 0 AND category = lower(category)", name="category_normalized"
        ),
        CheckConstraint("price > 0", name="price_positive"),
        CheckConstraint("jsonb_typeof(specifications) = 'object'", name="specifications_is_object"),
        CheckConstraint("rating IS NULL OR (rating >= 0 AND rating <= 5)", name="rating_range"),
        CheckConstraint("rating_count >= 0", name="rating_count_non_negative"),
        CheckConstraint("rating_count > 0 OR rating IS NULL", name="rating_requires_reviews"),
        CheckConstraint(
            "availability IN ('in_stock', 'out_of_stock', 'discontinued')",
            name="availability_valid",
        ),
        Index("ix_products_category_price", "category", "price"),
        Index("ix_products_brand", "brand"),
        Index(
            "ix_products_specifications_gin",
            "specifications",
            postgresql_using="gin",
            postgresql_ops={"specifications": "jsonb_path_ops"},
        ),
    )

    # Fetch server-generated values (created_at, updated_at, defaults) in the same INSERT/UPDATE
    # via RETURNING. Without this, reading them later triggers a lazy load, which async forbids.
    __mapper_args__ = {"eager_defaults": True}

    def __repr__(self) -> str:
        return f"<Product {self.product_id} {self.name!r}>"

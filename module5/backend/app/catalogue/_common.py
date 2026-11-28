"""Shared helpers for the synthetic catalogue.

The catalogue is plain data (dicts) built with the standard library only. It is turned into
validated ``ProductCreate`` objects later, by the seeder, so every row goes through the same
Pydantic validation as real data would.
"""
from __future__ import annotations

from typing import Any

Record = dict[str, Any]

LAPTOP = "laptop"
SMARTPHONE = "smartphone"
HEADPHONES = "headphones"
SMARTWATCH = "smartwatch"

IN_STOCK = "in_stock"
OUT_OF_STOCK = "out_of_stock"
DISCONTINUED = "discontinued"


def storage_label(gb: int) -> str:
    """256 -> '256GB', 1024 -> '1TB', 2048 -> '2TB'."""
    if gb >= 1024 and gb % 1024 == 0:
        return f"{gb // 1024}TB"
    return f"{gb}GB"


def pick(options: tuple[str, ...], index: int) -> str:
    """Deterministic 'variety': the same index always gives the same option."""
    return options[index % len(options)]


def make_record(
    *,
    product_id: str,
    name: str,
    brand: str,
    category: str,
    description: str,
    price: int,
    specifications: dict[str, Any],
    features: list[str],
    rating: float | None,
    rating_count: int,
    availability: str,
) -> Record:
    """Build one catalogue record. Prices are whole rupees; ratings have two decimals.

    Money and ratings are strings ("54990.00", "4.30"), never floats, so Decimal conversion is exact.
    """
    if rating is None and rating_count != 0:
        raise ValueError(f"{product_id}: an unrated product must have rating_count == 0")
    if rating is not None and rating_count <= 0:
        raise ValueError(f"{product_id}: a rated product needs rating_count > 0")
    return {
        "product_id": product_id,
        "name": name,
        "description": description,
        "category": category,
        "brand": brand,
        "price": f"{price}.00",
        "specifications": specifications,
        "features": features,
        "rating": None if rating is None else f"{rating:.2f}",
        "rating_count": rating_count,
        "availability": availability,
    }

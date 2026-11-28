"""The database must reject bad data on its own, even if Pydantic is bypassed.
These tests insert rows with the raw ORM model to hit the constraints directly."""
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Product


def row(**overrides) -> dict:
    data = {
        "product_id": "CON-0001", "name": "Widget", "description": "A widget.", "category": "gadget",
        "brand": "Acme", "price": Decimal("10.00"), "specifications": {}, "features": [],
        "rating": None, "rating_count": 0, "availability": "in_stock",
    }  # fmt: skip
    data.update(overrides)
    return data


async def test_a_valid_row_is_accepted(session):
    session.add(Product(**row()))
    await session.flush()


BAD_ROWS = [
    ({"price": Decimal("0")}, "ck_products_price_positive"),
    ({"price": Decimal("-5")}, "ck_products_price_positive"),
    ({"product_id": "ab"}, "ck_products_product_id_format"),
    ({"product_id": "con-0001"}, "ck_products_product_id_format"),
    ({"product_id": "-CON"}, "ck_products_product_id_format"),
    ({"name": "   "}, "ck_products_name_not_blank"),
    ({"brand": " "}, "ck_products_brand_not_blank"),
    ({"description": ""}, "ck_products_description_not_blank"),
    ({"category": "Gadget"}, "ck_products_category_normalized"),
    ({"category": ""}, "ck_products_category_normalized"),
    ({"rating": Decimal("5.01"), "rating_count": 3}, "ck_products_rating_range"),
    ({"rating": Decimal("-0.10"), "rating_count": 3}, "ck_products_rating_range"),
    ({"rating_count": -1}, "ck_products_rating_count_non_negative"),
    ({"rating": Decimal("4.00"), "rating_count": 0}, "ck_products_rating_requires_reviews"),
    ({"specifications": []}, "ck_products_specifications_is_object"),
    ({"specifications": "text"}, "ck_products_specifications_is_object"),
    ({"availability": "sold"}, "ck_products_availability_valid"),
]


@pytest.mark.parametrize("overrides,constraint", BAD_ROWS)
async def test_check_constraints_reject_bad_rows(session, overrides, constraint):
    session.add(Product(**row(**overrides)))
    with pytest.raises(IntegrityError) as exc:
        await session.flush()
    assert constraint in str(exc.value)


async def test_primary_key_is_unique(session):
    session.add(Product(**row()))
    await session.flush()
    session.add(Product(**row(name="Another", brand="Other")))
    with pytest.raises(IntegrityError) as exc:
        await session.flush()
    assert "pk_products" in str(exc.value)


async def test_brand_and_name_pair_is_unique(session):
    session.add(Product(**row()))
    await session.flush()
    session.add(Product(**row(product_id="CON-0002")))
    with pytest.raises(IntegrityError) as exc:
        await session.flush()
    assert "uq_products_brand_name" in str(exc.value)


async def test_same_name_is_allowed_for_different_brands(session):
    session.add_all([Product(**row()), Product(**row(product_id="CON-0002", brand="Other"))])
    await session.flush()


async def test_required_columns_reject_null(session):
    session.add(Product(**row(name=None)))
    with pytest.raises(IntegrityError, match="null value"):
        await session.flush()


async def test_server_defaults_are_applied(session):
    minimal = Product(
        product_id="CON-0009", name="Min", description="d", category="gadget", brand="Acme",
        price=Decimal("1.00"),
    )  # fmt: skip
    session.add(minimal)
    await session.flush()
    assert minimal.specifications == {}
    assert minimal.features == []
    assert minimal.rating is None
    assert minimal.rating_count == 0
    assert minimal.availability == "in_stock"
    assert minimal.created_at is not None and minimal.updated_at == minimal.created_at

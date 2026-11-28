from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.product import ProductCreate, ProductUpdate
from tests.factories import make_product, product_data


def test_valid_product():
    p = make_product()
    assert p.product_id == "LAP-0001"
    assert p.price == Decimal("54990.00")
    assert p.availability == "in_stock"  # stored as a plain string (use_enum_values)


def test_defaults_for_optional_fields():
    p = ProductCreate(
        product_id="TST-001", name="X", description="d", category="c", brand="b", price=1
    )
    assert p.specifications == {}
    assert p.features == []
    assert p.rating is None
    assert p.rating_count == 0
    assert p.availability == "in_stock"


def test_text_is_stripped_and_category_lowercased():
    p = make_product(name="  AeroBook  ", category="  Laptop ", brand=" Aero ")
    assert (p.name, p.category, p.brand) == ("AeroBook", "laptop", "Aero")


@pytest.mark.parametrize("bad_id", ["ab", "lap-001", "-LAP", "LAP 001", "A" * 33, ""])
def test_invalid_product_id(bad_id):
    with pytest.raises(ValidationError):
        make_product(product_id=bad_id)


@pytest.mark.parametrize("bad_price", [0, -1, Decimal("10.999"), Decimal("123456789.00")])
def test_invalid_price(bad_price):
    with pytest.raises(ValidationError):
        make_product(price=bad_price)


@pytest.mark.parametrize("bad_rating", [Decimal("-0.1"), Decimal("5.01"), Decimal("4.123")])
def test_invalid_rating(bad_rating):
    with pytest.raises(ValidationError):
        make_product(rating=bad_rating)


def test_rating_requires_reviews():
    with pytest.raises(ValidationError, match="rating_count"):
        make_product(rating=Decimal("4.5"), rating_count=0)


def test_unrated_product_is_allowed():
    p = make_product(rating=None, rating_count=0)
    assert p.rating is None


def test_invalid_availability():
    with pytest.raises(ValidationError):
        make_product(availability="sold_out")


def test_blank_feature_rejected():
    with pytest.raises(ValidationError):
        make_product(features=["ok", "   "])


def test_unknown_field_rejected():
    with pytest.raises(ValidationError):
        ProductCreate(**product_data(), pricee=5)


def test_update_only_tracks_sent_fields():
    patch = ProductUpdate(price=Decimal("100.00"))
    assert patch.model_dump(exclude_unset=True) == {"price": Decimal("100.00")}


def test_update_cannot_change_product_id():
    with pytest.raises(ValidationError):
        ProductUpdate(product_id="NEW-001")


@pytest.mark.parametrize("field", ["name", "price", "availability", "specifications", "features"])
def test_update_rejects_null_for_required_fields(field):
    with pytest.raises(ValidationError, match="cannot be null"):
        ProductUpdate(**{field: None})


def test_update_allows_clearing_rating():
    patch = ProductUpdate(rating=None)
    assert patch.model_dump(exclude_unset=True) == {"rating": None}


def test_update_rating_with_zero_count_rejected():
    with pytest.raises(ValidationError, match="rating_count"):
        ProductUpdate(rating=Decimal("4.0"), rating_count=0)

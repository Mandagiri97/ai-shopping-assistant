"""Every catalogue record must pass the same Pydantic validation as real data."""
from decimal import Decimal

from app.catalogue import build_catalogue_records
from app.schemas.product import Availability, ProductCreate
from app.services.catalogue_seeder import to_product_create

RECORDS = build_catalogue_records()


def test_every_record_passes_productcreate_validation():
    products = [to_product_create(r) for r in RECORDS]
    assert len(products) == len(RECORDS) >= 150


def test_validation_preserves_prices_and_ratings_exactly():
    by_id = {r["product_id"]: to_product_create(r) for r in RECORDS}
    assert by_id["LAP-0005"].price == Decimal("34999.00")
    assert by_id["LAP-0006"].price == Decimal("35000.00")
    assert by_id["LAP-0007"].price == Decimal("35001.00")
    assert by_id["LAP-0001"].rating == Decimal("3.90")


def test_unrated_products_validate_with_null_rating_and_zero_count():
    unrated = [p for p in map(to_product_create, RECORDS) if p.rating is None]
    assert len(unrated) == 10
    assert all(p.rating_count == 0 for p in unrated)


def test_availability_values_are_stored_as_plain_strings():
    products = [to_product_create(r) for r in RECORDS]
    assert {p.availability for p in products} == {a.value for a in Availability}
    assert all(type(p.availability) is str for p in products)


def test_records_contain_no_fields_unknown_to_the_schema():
    # ProductCreate forbids extra fields, so this would raise if a record had a typo'd key.
    ProductCreate(**RECORDS[0])
    try:
        ProductCreate(**{**RECORDS[0], "pricee": "1.00"})
    except ValueError:
        pass
    else:
        raise AssertionError("extra fields must be rejected")

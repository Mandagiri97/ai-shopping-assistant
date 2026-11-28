"""ProductService rules, with an in-memory fake repository (no database)."""
from decimal import Decimal

import pytest

from app.catalogue import build_catalogue_records
from app.core.exceptions import BadRequestError, NotFoundError
from app.schemas.product import Availability
from app.services.catalogue_seeder import CatalogueSeeder, to_product_create
from app.services.product_service import ProductService
from tests.fakes import FakeProductRepository

RECORDS = build_catalogue_records()


@pytest.fixture
async def service() -> ProductService:
    repo = FakeProductRepository()
    await CatalogueSeeder(repo).seed([to_product_create(r) for r in RECORDS])
    return ProductService(repo)


async def test_min_price_above_max_price_is_rejected(service):
    with pytest.raises(BadRequestError, match="min_price"):
        await service.list_products(min_price=Decimal("100"), max_price=Decimal("50"))


async def test_negative_prices_are_rejected(service):
    with pytest.raises(BadRequestError, match="negative"):
        await service.list_products(min_price=Decimal("-1"))


@pytest.mark.parametrize("kwargs", [{"limit": 0}, {"limit": 201}, {"offset": -1}])
async def test_invalid_paging_is_a_bad_request_not_a_server_error(service, kwargs):
    with pytest.raises(BadRequestError):
        await service.list_products(**kwargs)


async def test_brand_matching_is_case_insensitive(service):
    exact = await service.list_products(brand="Aerion", limit=200)
    lower = await service.list_products(brand="  aerion ", limit=200)
    assert exact.total == lower.total == sum(1 for r in RECORDS if r["brand"] == "Aerion")
    assert {p.brand for p in lower.items} == {"Aerion"}


async def test_unknown_brand_returns_an_empty_page_not_an_error(service):
    page = await service.list_products(brand="NoSuchBrand")
    assert (page.items, page.total) == ([], 0)


async def test_total_ignores_paging(service):
    page = await service.list_products(category="laptop", limit=10, offset=10)
    assert page.total == 60
    assert len(page.items) == 10
    assert page.items[0].product_id == "LAP-0011"


async def test_filters_combine(service):
    page = await service.list_products(
        category="laptop", availability=Availability.IN_STOCK, max_price=Decimal("60000"), limit=200
    )
    expected = [
        r for r in RECORDS
        if r["category"] == "laptop" and r["availability"] == "in_stock" and Decimal(r["price"]) <= 60000
    ]  # fmt: skip
    assert page.total == len(expected) == len(page.items)


async def test_get_product_normalises_the_id(service):
    assert (await service.get_product(" lap-0001 ")).product_id == "LAP-0001"


async def test_get_unknown_product_raises_not_found(service):
    with pytest.raises(NotFoundError):
        await service.get_product("LAP-9999")


async def test_catalogue_summary_counts(service):
    summary = await service.catalogue_summary()
    assert summary.total == 150
    assert summary.by_category == {"laptop": 60, "smartphone": 40, "headphones": 25, "smartwatch": 25}
    assert summary.by_availability == {"in_stock": 132, "out_of_stock": 12, "discontinued": 6}
    assert summary.unrated == 10

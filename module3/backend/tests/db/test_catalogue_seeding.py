"""Seeding the 150-product catalogue into REAL PostgreSQL: counts, idempotency, filtering."""
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from app.catalogue import build_catalogue_records
from app.models import Product
from app.schemas.product import Availability
from app.services.catalogue_seeder import CatalogueSeeder, to_product_create, verify_catalogue
from app.services.product_service import ProductService

RECORDS = build_catalogue_records()
PRODUCTS = [to_product_create(r) for r in RECORDS]


async def row_count(session) -> int:
    return (await session.execute(select(func.count()).select_from(Product))).scalar_one()


# ---------------------------------------------------------------- record counts after seeding
async def test_seeding_creates_exactly_150_products(session, repo):
    report = await CatalogueSeeder(repo).seed(PRODUCTS)
    assert (report.created, report.updated, report.unchanged) == (150, 0, 0)
    assert await row_count(session) == 150


async def test_counts_by_category_match_the_requirements(session, seeded):
    rows = await session.execute(select(Product.category, func.count()).group_by(Product.category))
    assert dict(rows.all()) == {"laptop": 60, "smartphone": 40, "headphones": 25, "smartwatch": 25}


async def test_counts_by_availability_and_unrated(session, seeded):
    rows = await session.execute(select(Product.availability, func.count()).group_by(Product.availability))
    assert dict(rows.all()) == {"in_stock": 132, "out_of_stock": 12, "discontinued": 6}
    unrated = (await session.execute(select(func.count()).where(Product.rating.is_(None)))).scalar_one()
    assert unrated == 10


async def test_product_service_summary_verifies_cleanly(repo, seeded):
    summary = await ProductService(repo).catalogue_summary()
    assert summary.total == 150
    assert verify_catalogue(summary, RECORDS) == []


async def test_verification_detects_a_missing_product(session, repo, seeded):
    await repo.delete("LAP-0001")
    summary = await ProductService(repo).catalogue_summary()
    problems = verify_catalogue(summary, RECORDS)
    assert any("total products" in p for p in problems)
    assert any("category 'laptop'" in p for p in problems)


# ---------------------------------------------------------------- idempotency
async def snapshot(session):
    """Column values read straight from PostgreSQL (a column query bypasses the identity map)."""
    rows = await session.execute(
        select(Product.product_id, Product.updated_at, Product.price, Product.rating, Product.specifications, Product.features)
        .order_by(Product.product_id)
    )
    return [tuple(row) for row in rows.all()]


async def test_second_run_creates_nothing_and_changes_nothing(session, repo):
    seeder = CatalogueSeeder(repo)
    await seeder.seed(PRODUCTS)
    before = await snapshot(session)
    session.expunge_all()  # so the second run compares values freshly LOADED from PostgreSQL

    report = await seeder.seed(PRODUCTS)

    assert (report.created, report.updated, report.unchanged) == (0, 0, 150)
    assert await row_count(session) == 150
    assert await snapshot(session) == before  # not even updated_at moved: no UPDATE was issued


async def test_five_consecutive_runs_still_give_150(session, repo):
    seeder = CatalogueSeeder(repo)
    for _ in range(5):
        await seeder.seed(PRODUCTS)
    assert await row_count(session) == 150


async def test_a_manually_changed_row_is_repaired_by_reseeding(session, repo, seeded):
    product = await repo.get("LAP-0001")
    product.price = Decimal("1.00")
    await session.flush()

    report = await CatalogueSeeder(repo).seed(PRODUCTS)

    assert (report.updated, report.unchanged) == (1, 149)
    session.expunge_all()
    assert (await repo.get("LAP-0001")).price == Decimal("24990.00")


async def test_seeded_data_round_trips_through_jsonb_and_arrays_unchanged(session, repo, seeded):
    session.expunge_all()  # force real reads from PostgreSQL
    by_id = {r["product_id"]: r for r in RECORDS}
    for product in await repo.list(limit=200):
        record = by_id[product.product_id]
        assert product.specifications == record["specifications"]
        assert product.features == record["features"]
        assert product.price == Decimal(record["price"])


# ---------------------------------------------------------------- listing and filtering
def expected_ids(**f) -> list[str]:
    def keep(r) -> bool:
        price = Decimal(r["price"])
        return (
            (f.get("category") is None or r["category"] == f["category"])
            and (f.get("brand") is None or r["brand"] == f["brand"])
            and (f.get("availability") is None or r["availability"] == f["availability"])
            and (f.get("min_price") is None or price >= f["min_price"])
            and (f.get("max_price") is None or price <= f["max_price"])
        )

    return sorted(r["product_id"] for r in RECORDS if keep(r))


@pytest.mark.parametrize(
    "filters",
    [
        {"category": "laptop"},
        {"category": "smartphone"},
        {"category": "headphones"},
        {"category": "smartwatch"},
        {"brand": "Aerion"},
        {"availability": "out_of_stock"},
        {"availability": "discontinued"},
        {"category": "laptop", "max_price": Decimal("60000")},
        {"category": "laptop", "min_price": Decimal("60000"), "max_price": Decimal("100000")},
        {"category": "laptop", "availability": "in_stock", "max_price": Decimal("35000")},
        {"category": "smartphone", "min_price": Decimal("20000"), "max_price": Decimal("20000")},
        {"category": "tablet"},
    ],
)
async def test_filters_match_the_catalogue_definition(repo, seeded, filters):
    listed = [p.product_id for p in await repo.list(limit=200, **filters)]
    assert listed == expected_ids(**filters)
    assert await repo.count(**filters) == len(listed)


@pytest.mark.parametrize(
    "category,price,expected_count",
    [
        ("laptop", 34999, 1), ("laptop", 35000, 1), ("laptop", 35001, 1),
        ("laptop", 59999, 1), ("laptop", 60000, 1), ("laptop", 60001, 1),
        ("laptop", 100000, 1), ("laptop", 44990, 3), ("laptop", 79990, 3),
        ("headphones", 5000, 1), ("smartwatch", 10000, 1),
    ],
)  # fmt: skip
async def test_exact_price_filters_find_boundary_and_tied_products(repo, seeded, category, price, expected_count):
    exact = Decimal(price)
    found = await repo.list(category=category, min_price=exact, max_price=exact, limit=200)
    assert len(found) == expected_count


async def test_budget_boundary_is_inclusive_on_both_sides(repo, seeded):
    at_or_below = {p.product_id for p in await repo.list(category="laptop", max_price=Decimal("60000"), limit=200)}
    below = {p.product_id for p in await repo.list(category="laptop", max_price=Decimal("59999"), limit=200)}
    assert len(at_or_below) - len(below) == 1  # exactly the Rs 60,000 laptop
    above = {p.product_id for p in await repo.list(category="laptop", min_price=Decimal("60001"), limit=200)}
    assert not above & at_or_below


async def test_brand_filter_via_service_is_case_insensitive(repo, seeded):
    service = ProductService(repo)
    page = await service.list_products(brand="voltix", limit=200)
    assert page.total == len([r for r in RECORDS if r["brand"] == "Voltix"])


async def test_pagination_walks_the_whole_catalogue_without_gaps_or_repeats(repo, seeded):
    service = ProductService(repo)
    seen: list[str] = []
    for offset in range(0, 150, 40):
        page = await service.list_products(limit=40, offset=offset)
        assert page.total == 150
        seen += [p.product_id for p in page.items]
    assert seen == sorted(r["product_id"] for r in RECORDS)


async def test_unrated_discontinued_and_out_of_stock_products_are_all_stored_and_listable(repo, seeded):
    out_of_stock = await repo.list(availability=Availability.OUT_OF_STOCK, limit=200)
    discontinued = await repo.list(availability=Availability.DISCONTINUED, limit=200)
    assert (len(out_of_stock), len(discontinued)) == (12, 6)
    unrated = [p for p in await repo.list(limit=200) if p.rating is None]
    assert len(unrated) == 10 and all(p.rating_count == 0 for p in unrated)


async def test_spec_queries_the_gin_index_exists_for_work_on_seeded_data(session, seeded):
    rows = await session.execute(
        select(Product.product_id)
        .where(Product.category == "laptop", Product.specifications.contains({"ram_gb": 32}))
        .order_by(Product.product_id)
    )
    expected = sorted(
        r["product_id"] for r in RECORDS if r["category"] == "laptop" and r["specifications"]["ram_gb"] == 32
    )
    assert rows.scalars().all() == expected and expected


async def test_numeric_spec_comparison_in_sql_matches_python(session, seeded):
    rows = await session.execute(
        select(Product.product_id).where(
            Product.category == "laptop",
            text("(specifications->>'battery_hours')::int >= 12"),
        )
    )
    expected = sorted(
        r["product_id"]
        for r in RECORDS
        if r["category"] == "laptop" and r["specifications"].get("battery_hours", 0) >= 12
    )
    assert sorted(rows.scalars().all()) == expected and expected


async def test_missing_spec_keys_are_really_absent_in_the_database(session, seeded):
    missing = await session.execute(
        select(func.count()).where(Product.category == "laptop", ~Product.specifications.has_key("battery_hours"))
    )
    assert missing.scalar_one() == 3

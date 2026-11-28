"""Seeder behaviour with an in-memory fake repository: create / update / skip / dry-run."""
from decimal import Decimal

from app.catalogue import build_catalogue_records
from app.schemas.product import ProductCreate
from app.services.catalogue_seeder import (
    CatalogueSeeder,
    diff_fields,
    to_product_create,
    verify_catalogue,
)
from app.services.product_service import CatalogueSummary
from tests.fakes import FakeProductRepository

RECORDS = build_catalogue_records()
PRODUCTS = [to_product_create(r) for r in RECORDS]


async def test_first_run_creates_every_product():
    repo = FakeProductRepository()
    report = await CatalogueSeeder(repo).seed(PRODUCTS)
    assert (report.created, report.updated, report.unchanged) == (150, 0, 0)
    assert len(repo.rows) == 150


async def test_second_run_changes_nothing():
    repo = FakeProductRepository()
    seeder = CatalogueSeeder(repo)
    await seeder.seed(PRODUCTS)
    writes_after_first_run = len(repo.writes)

    report = await seeder.seed(PRODUCTS)

    assert (report.created, report.updated, report.unchanged) == (0, 0, 150)
    assert len(repo.rows) == 150
    assert len(repo.writes) == writes_after_first_run  # not a single write


async def test_running_many_times_never_creates_duplicates():
    repo = FakeProductRepository()
    seeder = CatalogueSeeder(repo)
    for _ in range(4):
        await seeder.seed(PRODUCTS)
    assert len(repo.rows) == 150


async def test_a_changed_product_is_updated_and_only_that_product():
    repo = FakeProductRepository()
    seeder = CatalogueSeeder(repo)
    await seeder.seed(PRODUCTS)
    repo.rows["LAP-0001"].price = Decimal("1.00")  # someone edited the database
    repo.rows["PHN-0001"].availability = "discontinued"

    report = await seeder.seed(PRODUCTS)

    assert (report.created, report.updated, report.unchanged) == (0, 2, 148)
    assert sorted(report.updated_ids) == ["LAP-0001", "PHN-0001"]
    assert repo.rows["LAP-0001"].price == Decimal("24990.00")
    assert repo.rows["PHN-0001"].availability == "in_stock"


async def test_a_deleted_product_is_recreated():
    repo = FakeProductRepository()
    seeder = CatalogueSeeder(repo)
    await seeder.seed(PRODUCTS)
    del repo.rows["WCH-0007"]
    report = await seeder.seed(PRODUCTS)
    assert (report.created, report.unchanged) == (1, 149)


async def test_products_not_in_the_catalogue_are_left_alone():
    repo = FakeProductRepository()
    seeder = CatalogueSeeder(repo)
    await seeder.seed(PRODUCTS)
    extra = ProductCreate(**{**RECORDS[0], "product_id": "EXTRA-0001", "name": "Not in catalogue"})
    await repo.create(extra)
    await seeder.seed(PRODUCTS)
    assert "EXTRA-0001" in repo.rows


async def test_dry_run_reports_but_writes_nothing():
    repo = FakeProductRepository()
    report = await CatalogueSeeder(repo).seed(PRODUCTS, dry_run=True)
    assert report.created == 150
    assert repo.rows == {} and repo.writes == []


async def test_a_cleared_rating_is_synced_back():
    repo = FakeProductRepository()
    seeder = CatalogueSeeder(repo)
    await seeder.seed(PRODUCTS)
    unrated_id = next(p.product_id for p in PRODUCTS if p.rating is None)
    repo.rows[unrated_id].rating = Decimal("4.00")
    repo.rows[unrated_id].rating_count = 5
    await seeder.seed(PRODUCTS)
    assert repo.rows[unrated_id].rating is None
    assert repo.rows[unrated_id].rating_count == 0


# ------------------------------------------------------------------ diff_fields
async def test_diff_fields_is_empty_for_identical_data_and_names_changed_fields():
    repo = FakeProductRepository()
    desired = PRODUCTS[0]
    row = await repo.create(desired)
    assert diff_fields(row, desired) == {}
    row.price = Decimal("5.00")
    row.features = ["something else"]
    assert set(diff_fields(row, desired)) == {"price", "features"}


# ------------------------------------------------------------------ verification
def summary_for_full_catalogue() -> CatalogueSummary:
    return CatalogueSummary(
        total=150,
        by_category={"laptop": 60, "smartphone": 40, "headphones": 25, "smartwatch": 25},
        by_availability={"in_stock": 132, "out_of_stock": 12, "discontinued": 6},
        unrated=10,
    )


def test_verify_passes_for_a_correctly_seeded_database():
    assert verify_catalogue(summary_for_full_catalogue(), RECORDS) == []


def test_verify_reports_every_kind_of_mismatch():
    bad = CatalogueSummary(
        total=149,
        by_category={"laptop": 59, "smartphone": 40, "headphones": 25, "smartwatch": 25},
        by_availability={"in_stock": 131, "out_of_stock": 12, "discontinued": 6},
        unrated=9,
    )
    problems = verify_catalogue(bad, RECORDS)
    joined = "\n".join(problems)
    assert "total products" in joined
    assert "category 'laptop'" in joined
    assert "availability 'in_stock'" in joined
    assert "unrated" in joined


def test_verify_flags_an_unexpected_category():
    summary = summary_for_full_catalogue()
    summary = CatalogueSummary(
        total=151,
        by_category={**summary.by_category, "tablet": 1},
        by_availability=summary.by_availability,
        unrated=summary.unrated,
    )
    assert any("unexpected category 'tablet'" in p for p in verify_catalogue(summary, RECORDS))

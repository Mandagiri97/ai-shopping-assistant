from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.exceptions import BadRequestError, ConflictError
from app.models import Product
from app.schemas.product import Availability, ProductUpdate
from tests.factories import make_product


async def seed_catalogue(repo):
    """Five products across categories/brands/prices/availability."""
    items = [
        make_product(product_id="LAP-0001", name="AeroBook 14", brand="Aero", category="laptop",
                     price=Decimal("54990"), specifications={"ram_gb": 16}, features=["backlit keyboard"]),
        make_product(product_id="LAP-0002", name="StudyMate 11", brand="Study", category="laptop",
                     price=Decimal("28990"), specifications={"ram_gb": 8}, features=[], rating=None, rating_count=0),
        make_product(product_id="LAP-0003", name="ForgeBook G15", brand="Aero", category="laptop",
                     price=Decimal("79990"), specifications={"ram_gb": 16}, availability="out_of_stock"),
        make_product(product_id="PHN-0001", name="Nova X5", brand="Nova", category="smartphone",
                     price=Decimal("18999"), specifications={"ram_gb": 8}),
        make_product(product_id="PHN-0002", name="Nova Pro", brand="Nova", category="smartphone",
                     price=Decimal("34999"), specifications={"ram_gb": 12}, availability="discontinued"),
    ]  # fmt: skip
    for item in items:
        await repo.create(item)


# ---------------------------------------------------------------- create / get
async def test_create_returns_product_with_server_generated_fields(repo):
    product = await repo.create(make_product())
    assert product.product_id == "LAP-0001"
    assert product.price == Decimal("54990.00")
    assert product.created_at is not None
    assert product.updated_at == product.created_at


async def test_create_round_trips_jsonb_arrays_and_decimals_from_the_database(repo, session):
    await repo.create(make_product())
    session.expunge_all()  # drop the in-memory copy so get() really reads from PostgreSQL

    loaded = await repo.get("LAP-0001")
    assert loaded.specifications["ram_gb"] == 16
    assert loaded.specifications["ports"] == ["USB-C", "HDMI", "USB-A"]
    assert loaded.specifications["weight_kg"] == 1.3
    assert loaded.features == ["backlit keyboard", "fingerprint reader"]
    assert loaded.price == Decimal("54990.00")
    assert loaded.rating == Decimal("4.35")


async def test_get_returns_none_for_unknown_id(repo):
    assert await repo.get("NOPE-001") is None


async def test_duplicate_product_id_raises_conflict(repo):
    await repo.create(make_product())
    with pytest.raises(ConflictError, match="product_id already exists"):
        await repo.create(make_product(name="Different name"))


async def test_duplicate_brand_and_name_raises_conflict(repo):
    await repo.create(make_product())
    with pytest.raises(ConflictError, match="brand and name"):
        await repo.create(make_product(product_id="LAP-0002"))


async def test_session_stays_usable_after_a_failed_write(repo):
    """The SAVEPOINT means one rejected insert does not poison the whole transaction."""
    await repo.create(make_product())
    with pytest.raises(ConflictError):
        await repo.create(make_product())
    created = await repo.create(make_product(product_id="LAP-0002", name="Other"))
    assert created.product_id == "LAP-0002"
    assert len(await repo.list()) == 2


# ---------------------------------------------------------------- list
async def test_list_is_ordered_by_product_id(repo):
    await seed_catalogue(repo)
    ids = [p.product_id for p in await repo.list()]
    assert ids == ["LAP-0001", "LAP-0002", "LAP-0003", "PHN-0001", "PHN-0002"]


async def test_list_pagination(repo):
    await seed_catalogue(repo)
    page1 = [p.product_id for p in await repo.list(limit=2, offset=0)]
    page2 = [p.product_id for p in await repo.list(limit=2, offset=2)]
    page3 = [p.product_id for p in await repo.list(limit=2, offset=4)]
    assert page1 == ["LAP-0001", "LAP-0002"]
    assert page2 == ["LAP-0003", "PHN-0001"]
    assert page3 == ["PHN-0002"]


@pytest.mark.parametrize(
    "filters,expected",
    [
        ({"category": "laptop"}, ["LAP-0001", "LAP-0002", "LAP-0003"]),
        ({"category": " Laptop "}, ["LAP-0001", "LAP-0002", "LAP-0003"]),  # normalised like on write
        ({"brand": "Nova"}, ["PHN-0001", "PHN-0002"]),
        ({"availability": "in_stock"}, ["LAP-0001", "LAP-0002", "PHN-0001"]),
        ({"availability": Availability.OUT_OF_STOCK}, ["LAP-0003"]),
        ({"max_price": Decimal("34999")}, ["LAP-0002", "PHN-0001", "PHN-0002"]),  # inclusive
        ({"min_price": Decimal("54990")}, ["LAP-0001", "LAP-0003"]),
        ({"category": "laptop", "max_price": Decimal("60000"), "availability": "in_stock"}, ["LAP-0001", "LAP-0002"]),
        ({"category": "tablet"}, []),
    ],
)
async def test_list_filters(repo, filters, expected):
    await seed_catalogue(repo)
    assert [p.product_id for p in await repo.list(**filters)] == expected


@pytest.mark.parametrize("kwargs", [{"limit": 0}, {"limit": 201}, {"offset": -1}])
async def test_list_rejects_invalid_paging(repo, kwargs):
    with pytest.raises(ValueError):
        await repo.list(**kwargs)


async def test_jsonb_containment_and_array_queries_work(repo, session):
    """The queries the GIN index exists for, and array membership for features."""
    await seed_catalogue(repo)
    ram16 = await session.execute(
        select(Product.product_id).where(Product.specifications.contains({"ram_gb": 16})).order_by(Product.product_id)
    )
    assert ram16.scalars().all() == ["LAP-0001", "LAP-0003"]
    backlit = await session.execute(select(Product.product_id).where(Product.features.contains(["backlit keyboard"])))
    assert "LAP-0001" in backlit.scalars().all()


# ---------------------------------------------------------------- update
async def test_update_changes_only_the_fields_sent(repo):
    created = await repo.create(make_product())
    original_name, original_specs = created.name, dict(created.specifications)

    updated = await repo.update("LAP-0001", ProductUpdate(price=Decimal("49990.00")))

    assert updated.price == Decimal("49990.00")
    assert updated.name == original_name
    assert updated.specifications == original_specs


async def test_update_bumps_updated_at_but_not_created_at(repo):
    created = await repo.create(make_product())
    created_at, first_updated_at = created.created_at, created.updated_at

    updated = await repo.update("LAP-0001", ProductUpdate(availability=Availability.OUT_OF_STOCK))

    assert updated.availability == "out_of_stock"
    assert updated.created_at == created_at
    assert updated.updated_at > first_updated_at


async def test_update_replaces_jsonb_and_array_values(repo, session):
    await repo.create(make_product())
    await repo.update("LAP-0001", ProductUpdate(specifications={"ram_gb": 32}, features=["touchscreen"]))
    session.expunge_all()
    loaded = await repo.get("LAP-0001")
    assert loaded.specifications == {"ram_gb": 32}
    assert loaded.features == ["touchscreen"]


async def test_update_can_clear_the_rating(repo):
    await repo.create(make_product(rating=Decimal("4.5"), rating_count=10))
    updated = await repo.update("LAP-0001", ProductUpdate(rating=None, rating_count=0))
    assert updated.rating is None and updated.rating_count == 0


async def test_update_unknown_id_returns_none(repo):
    assert await repo.update("NOPE-001", ProductUpdate(price=Decimal("1"))) is None


async def test_empty_update_changes_nothing(repo):
    created = await repo.create(make_product())
    before = created.updated_at
    result = await repo.update("LAP-0001", ProductUpdate())
    assert result.updated_at == before


async def test_update_that_violates_a_database_constraint_is_a_bad_request(repo):
    await repo.create(make_product(rating=None, rating_count=0))
    # Pydantic cannot see the stored rating_count, so the database CHECK is the safety net.
    with pytest.raises(BadRequestError, match="ck_products_rating_requires_reviews"):
        await repo.update("LAP-0001", ProductUpdate(rating=Decimal("4.5")))


async def test_update_to_a_duplicate_brand_name_raises_conflict(repo):
    await repo.create(make_product())
    await repo.create(make_product(product_id="LAP-0002", name="Other"))
    with pytest.raises(ConflictError, match="brand and name"):
        await repo.update("LAP-0002", ProductUpdate(name="AeroBook 14"))


# ---------------------------------------------------------------- delete
async def test_delete_removes_the_product(repo):
    await repo.create(make_product())
    assert await repo.delete("LAP-0001") is True
    assert await repo.get("LAP-0001") is None


async def test_delete_unknown_id_returns_false(repo):
    assert await repo.delete("NOPE-001") is False

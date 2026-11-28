import asyncio

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint, inspect, text

from app.models import Base, Product

EXPECTED_COLUMNS = {
    "product_id", "name", "description", "category", "brand", "price", "specifications",
    "features", "rating", "rating_count", "availability", "created_at", "updated_at",
}  # fmt: skip
EXPECTED_INDEXES = {"ix_products_category_price", "ix_products_brand", "ix_products_specifications_gin"}


async def test_products_table_has_expected_columns(engine):
    async with engine.connect() as conn:
        columns = await conn.run_sync(lambda c: inspect(c).get_columns("products"))
    by_name = {c["name"]: c for c in columns}
    assert set(by_name) == EXPECTED_COLUMNS
    assert by_name["rating"]["nullable"] is True  # NULL means "not yet rated"
    assert all(not c["nullable"] for n, c in by_name.items() if n != "rating")


async def test_indexes_and_unique_constraint_exist(engine):
    async with engine.connect() as conn:
        insp = await conn.run_sync(lambda c: inspect(c))
        indexes = {i["name"] for i in await conn.run_sync(lambda c: inspect(c).get_indexes("products"))}
        uniques = {u["name"] for u in await conn.run_sync(lambda c: inspect(c).get_unique_constraints("products"))}
    assert EXPECTED_INDEXES <= indexes
    assert "uq_products_brand_name" in uniques


async def test_gin_index_uses_jsonb_path_ops(engine):
    async with engine.connect() as conn:
        row = await conn.execute(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_products_specifications_gin'")
        )
    definition = row.scalar_one()
    assert "USING gin" in definition and "jsonb_path_ops" in definition


async def test_every_check_constraint_in_the_model_exists_in_the_database(engine):
    """Alembic's autogenerate does not compare CHECK constraints, so verify them explicitly."""
    expected = {
        c.name for c in Product.__table__.constraints if isinstance(c, CheckConstraint)
    }
    assert len(expected) == 11
    async with engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT conname FROM pg_constraint WHERE conrelid = 'products'::regclass AND contype = 'c'")
        )
    assert {r[0] for r in rows} == expected


async def test_models_and_migrations_have_not_drifted(engine):
    """If you change a model but forget the migration, this fails."""

    def diff(sync_conn):
        ctx = MigrationContext.configure(
            sync_conn, opts={"compare_type": True, "compare_server_default": True}
        )
        return compare_metadata(ctx, Base.metadata)

    async with engine.connect() as conn:
        differences = await conn.run_sync(diff)
    assert differences == [], f"models differ from migrations: {differences}"


async def test_downgrade_then_upgrade_roundtrip(engine, alembic_cfg):
    async def table_exists() -> bool:
        async with engine.connect() as conn:
            return await conn.run_sync(lambda c: inspect(c).has_table("products"))

    # Alembic's env.py calls asyncio.run(), which is illegal inside a running loop: use a thread.
    try:
        await asyncio.to_thread(command.downgrade, alembic_cfg, "base")
        assert not await table_exists()
    finally:
        await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
    assert await table_exists()

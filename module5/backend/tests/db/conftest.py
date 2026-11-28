from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.repositories.product_repository import ProductRepository

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def alembic_cfg(test_database_url) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = test_database_url
    cfg.attributes["configure_logging"] = False  # keep the app's / pytest's logging intact
    return cfg


@pytest.fixture(scope="session")
def migrated_db(test_database_url, alembic_cfg) -> str:
    """Build the test schema from the real migrations, from scratch, once per test run."""
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")
    return test_database_url


@pytest.fixture
async def engine(migrated_db):
    # NullPool + one engine per test: asyncpg connections are bound to an event loop,
    # and pytest-asyncio gives each test its own loop.
    engine = create_async_engine(migrated_db, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def session(engine):
    """A session inside an outer transaction that is ALWAYS rolled back: tests never leave data
    behind and never see each other's data. Code under test may still commit(): with
    create_savepoint that only releases a savepoint."""
    async with engine.connect() as connection:
        outer = await connection.begin()
        session = AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()


@pytest.fixture
def repo(session) -> ProductRepository:
    return ProductRepository(session)


# ---------------------------------------------------------------- Module 3: seeded catalogue
@pytest.fixture
async def seeded(repo):
    """The full 150-product catalogue, loaded through the real repository inside the test's
    always-rolled-back transaction, so nothing is ever left behind for other tests."""
    from app.catalogue import build_catalogue_records
    from app.services.catalogue_seeder import CatalogueSeeder, to_product_create

    records = build_catalogue_records()
    await CatalogueSeeder(repo).seed([to_product_create(r) for r in records])
    return records

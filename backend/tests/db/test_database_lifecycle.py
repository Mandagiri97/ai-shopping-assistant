"""Connection management, lifespan, readiness and transaction policy against real PostgreSQL."""
import httpx
import pytest
from pydantic import SecretStr

from app.api.dependencies import ProductRepoDep, SessionDep
from app.core.config import Settings
from app.core.database import Database
from app.core.exceptions import NotFoundError
from app.main import create_app
from app.repositories.product_repository import ProductRepository
from app.schemas.product import ProductCreate, ProductRead
from tests.factories import make_product, product_data

UNREACHABLE = "postgresql+asyncpg://shop:hunter2@127.0.0.1:1/nodb"


def settings_for(url: str, **extra) -> Settings:
    return Settings(_env_file=None, app_env="testing", log_format="json", database_url=SecretStr(url), **extra)


def http_client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    )


async def test_check_succeeds_against_a_live_database(migrated_db):
    db = Database(migrated_db)
    try:
        await db.check()
    finally:
        await db.dispose()


async def test_check_fails_for_an_unreachable_server():
    db = Database(UNREACHABLE, connect_timeout=1)
    try:
        with pytest.raises(Exception):
            await db.check()
    finally:
        await db.dispose()


async def test_lifespan_opens_engine_serves_ready_and_disposes_on_shutdown(migrated_db, monkeypatch):
    disposed = []
    original = Database.dispose

    async def tracking_dispose(self):
        disposed.append(True)
        await original(self)

    monkeypatch.setattr(Database, "dispose", tracking_dispose)

    app = create_app(settings_for(migrated_db))
    assert app.state.db is None  # nothing is created until startup
    async with app.router.lifespan_context(app):
        assert isinstance(app.state.db, Database)
        async with http_client(app) as client:
            response = await client.get("/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready", "checks": {"database": "ok"}}
        assert disposed == []
    assert disposed == [True]


async def test_app_starts_and_reports_not_ready_when_database_is_down(caplog):
    app = create_app(settings_for(UNREACHABLE, db_connect_timeout=1))
    async with app.router.lifespan_context(app):  # starting must not crash
        async with http_client(app) as client:
            ready = await client.get("/ready")
            health = await client.get("/health")
    assert ready.status_code == 503
    assert ready.json() == {"status": "not_ready", "checks": {"database": "unavailable"}}
    assert "hunter2" not in ready.text and "127.0.0.1" not in ready.text
    assert health.status_code == 200  # liveness unaffected


async def test_repository_never_commits_so_uncommitted_work_is_discarded(migrated_db):
    db = Database(migrated_db)
    try:
        async with db.session_factory() as session:
            await ProductRepository(session).create(make_product(product_id="UOW-0001"))
            # no commit: closing the session rolls back

        async with db.session_factory() as session:
            assert await ProductRepository(session).get("UOW-0001") is None

        async with db.session_factory() as session:
            await ProductRepository(session).create(make_product(product_id="UOW-0001"))
            await session.commit()

        async with db.session_factory() as session:
            assert await ProductRepository(session).get("UOW-0001") is not None
    finally:
        async with db.session_factory() as session:  # cleanup of the one committed row
            await ProductRepository(session).delete("UOW-0001")
            await session.commit()
        await db.dispose()


async def test_http_round_trip_through_dependencies_pydantic_repository_and_database(migrated_db):
    """Full chain: HTTP body -> Pydantic -> DI session/repository -> PostgreSQL -> Pydantic response."""
    app = create_app(settings_for(migrated_db))

    @app.post("/__test/products", status_code=201)
    async def create_product(body: ProductCreate, repo: ProductRepoDep, session: SessionDep):
        product = await repo.create(body)
        await session.commit()
        return ProductRead.model_validate(product)

    @app.get("/__test/products/{product_id}")
    async def read_product(product_id: str, repo: ProductRepoDep):
        product = await repo.get(product_id)
        if product is None:
            raise NotFoundError(f"Product {product_id} not found")
        return ProductRead.model_validate(product)

    @app.delete("/__test/products/{product_id}", status_code=204)
    async def delete_product(product_id: str, repo: ProductRepoDep, session: SessionDep):
        await repo.delete(product_id)
        await session.commit()

    body = product_data(product_id="HTTP-0001", price="1999.50", rating="4.2")
    async with app.router.lifespan_context(app), http_client(app) as client:
        try:
            created = await client.post("/__test/products", json=body)
            assert created.status_code == 201
            fetched = await client.get("/__test/products/HTTP-0001")
            assert fetched.status_code == 200
            assert fetched.json()["name"] == "AeroBook 14"
            assert fetched.json()["specifications"]["ram_gb"] == 16

            duplicate = await client.post("/__test/products", json=body)
            assert duplicate.status_code == 409
            assert duplicate.json()["error"]["code"] == "conflict"

            invalid = await client.post("/__test/products", json={**body, "price": -1})
            assert invalid.status_code == 422

            missing = await client.get("/__test/products/NOPE-001")
            assert missing.status_code == 404
        finally:
            await client.delete("/__test/products/HTTP-0001")

import httpx
import pytest
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import Settings
from app.main import create_app


class _TestEnv(BaseSettings):
    """Reads TEST_DATABASE_URL from the environment or backend/.env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)
    test_database_url: str | None = None


def pytest_collection_modifyitems(items):
    # Everything under tests/db/ needs real PostgreSQL: tag it so `-m "not db"` can skip it.
    for item in items:
        if item.nodeid.replace("\\", "/").startswith("tests/db/"):
            item.add_marker(pytest.mark.db)


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = _TestEnv().test_database_url
    if not url:
        # Fail loudly, never skip silently: a skipped DB suite must not look like a pass.
        pytest.fail(
            "TEST_DATABASE_URL is not set. Start PostgreSQL (docker compose up -d), put "
            "TEST_DATABASE_URL in backend/.env (see .env.example), or run: pytest -m 'not db'",
            pytrace=False,
        )
    return url


@pytest.fixture
def settings() -> Settings:
    # _env_file=None: tests must never depend on a developer's local .env
    return Settings(_env_file=None, app_env="testing", log_level="DEBUG", log_format="json")


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
async def client(app):
    # raise_app_exceptions=False lets us assert on the 500 response instead of the raw exception
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c

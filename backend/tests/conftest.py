import httpx
import pytest

from app.core.config import Settings
from app.main import create_app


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

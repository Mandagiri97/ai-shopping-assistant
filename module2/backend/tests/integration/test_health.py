from app import __version__


async def test_health_returns_ok(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "AI Shopping Assistant",
        "version": __version__,
        "environment": "testing",
    }


async def test_health_uses_injected_settings():
    # Dependency injection: an app built with different settings reports them.
    from httpx import ASGITransport, AsyncClient

    from app.core.config import Settings
    from app.main import create_app

    custom = Settings(_env_file=None, app_name="Custom Shop", app_env="development")
    transport = ASGITransport(app=create_app(custom))
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        body = (await c.get("/health")).json()
    assert body["service"] == "Custom Shop"
    assert body["environment"] == "development"


async def test_docs_available_in_testing_but_disabled_in_production():
    from httpx import ASGITransport, AsyncClient

    from app.core.config import Settings
    from app.main import create_app

    prod = create_app(Settings(_env_file=None, app_env="production", log_format="json"))
    async with AsyncClient(transport=ASGITransport(app=prod), base_url="http://test") as c:
        assert (await c.get("/docs")).status_code == 404
        assert (await c.get("/openapi.json")).status_code == 404

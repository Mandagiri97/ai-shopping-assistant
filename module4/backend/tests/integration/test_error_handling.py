import pytest

from app.core.exceptions import NotFoundError, ServiceUnavailableError


@pytest.fixture
def app_with_error_routes(app):
    """Adds throwaway routes that fail in each way we need to test."""

    @app.get("/__test/not-found")
    async def _not_found():
        raise NotFoundError("Product P999 not found")

    @app.get("/__test/unavailable")
    async def _unavailable():
        raise ServiceUnavailableError()

    @app.get("/__test/boom")
    async def _boom():
        raise RuntimeError("secret database password is hunter2")

    @app.get("/__test/items/{item_id}")
    async def _item(item_id: int):
        return {"item_id": item_id}

    return app


@pytest.fixture
async def err_client(app_with_error_routes):
    import httpx

    transport = httpx.ASGITransport(app=app_with_error_routes, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_app_error_maps_to_status_and_standard_body(err_client):
    response = await err_client.get("/__test/not-found")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["message"] == "Product P999 not found"
    assert error["request_id"] == response.headers["X-Request-ID"]


async def test_app_error_uses_default_message(err_client):
    response = await err_client.get("/__test/unavailable")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"


async def test_unknown_route_uses_standard_error_shape(err_client):
    response = await err_client.get("/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_404"


async def test_wrong_method_keeps_allow_header(err_client):
    response = await err_client.post("/health")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "http_405"
    assert "GET" in response.headers["allow"]


async def test_validation_error_lists_fields_but_not_input(err_client):
    response = await err_client.get("/__test/items/not-a-number")
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["field"] == "path.item_id"
    assert "not-a-number" not in response.text  # submitted input is never echoed


async def test_unhandled_exception_returns_generic_500_without_leaking(err_client):
    response = await err_client.get("/__test/boom", headers={"X-Request-ID": "trace-500"})
    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "internal_error"
    assert error["message"] == "An unexpected error occurred."
    assert "hunter2" not in response.text
    assert error["request_id"] == "trace-500"
    assert response.headers["X-Request-ID"] == "trace-500"

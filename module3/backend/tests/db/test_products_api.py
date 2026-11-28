"""GET /api/v1/products over HTTP, against the seeded real database (no committed data)."""
from decimal import Decimal

import pytest

from app.api.dependencies import get_db_session
from app.catalogue import build_catalogue_records

RECORDS = build_catalogue_records()
BY_ID = {r["product_id"]: r for r in RECORDS}


@pytest.fixture
async def api(app, session, client, seeded):
    """The app's DB dependency is pointed at the test's rollback-only session."""

    async def _session_override():
        yield session

    app.dependency_overrides[get_db_session] = _session_override
    yield client
    app.dependency_overrides.clear()


async def test_list_returns_first_page_with_total(api):
    response = await api.get("/api/v1/products")
    body = response.json()
    assert response.status_code == 200
    assert body["total"] == 150 and body["limit"] == 50 and body["offset"] == 0
    assert [p["product_id"] for p in body["items"]][:2] == ["HDP-0001", "HDP-0002"]  # ordered by id
    assert len(body["items"]) == 50


async def test_category_filter(api):
    body = (await api.get("/api/v1/products", params={"category": "laptop", "limit": 200})).json()
    assert body["total"] == 60 == len(body["items"])
    assert {p["category"] for p in body["items"]} == {"laptop"}


async def test_category_filter_is_case_insensitive(api):
    body = (await api.get("/api/v1/products", params={"category": "SmartPhone", "limit": 1})).json()
    assert body["total"] == 40


async def test_brand_filter_is_case_insensitive_and_unknown_brand_is_empty(api):
    found = (await api.get("/api/v1/products", params={"brand": "AERION", "limit": 200})).json()
    assert found["total"] == len([r for r in RECORDS if r["brand"] == "Aerion"])
    empty = await api.get("/api/v1/products", params={"brand": "Nope"})
    assert empty.status_code == 200 and empty.json()["items"] == [] and empty.json()["total"] == 0


@pytest.mark.parametrize("status,count", [("out_of_stock", 12), ("discontinued", 6), ("in_stock", 132)])
async def test_availability_filter(api, status, count):
    body = (await api.get("/api/v1/products", params={"availability": status, "limit": 200})).json()
    assert body["total"] == count


async def test_price_range_is_inclusive(api):
    body = (
        await api.get(
            "/api/v1/products",
            params={"category": "laptop", "min_price": 60000, "max_price": 60000},
        )
    ).json()
    assert [p["name"] for p in body["items"]] == ["Aero 14 Pro"]
    assert Decimal(str(body["items"][0]["price"])) == Decimal("60000")


async def test_combined_filters_for_a_typical_shopping_query(api):
    body = (
        await api.get(
            "/api/v1/products",
            params={"category": "laptop", "availability": "in_stock", "max_price": 60000, "limit": 200},
        )
    ).json()
    expected = {
        r["product_id"]
        for r in RECORDS
        if r["category"] == "laptop" and r["availability"] == "in_stock" and Decimal(r["price"]) <= 60000
    }
    assert {p["product_id"] for p in body["items"]} == expected
    assert body["total"] == len(expected)


async def test_pagination_total_is_stable_across_pages(api):
    page2 = (await api.get("/api/v1/products", params={"category": "laptop", "limit": 25, "offset": 25})).json()
    assert page2["total"] == 60 and len(page2["items"]) == 25
    assert page2["items"][0]["product_id"] == "LAP-0026"


async def test_min_price_above_max_price_is_a_400_with_the_standard_error_shape(api):
    response = await api.get("/api/v1/products", params={"min_price": 500, "max_price": 100})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"
    assert "request_id" in response.json()["error"]


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 201}, {"offset": -1}, {"min_price": -5}, {"availability": "sold_out"}, {"max_price": "abc"}],
)
async def test_invalid_query_parameters_are_422(api, params):
    response = await api.get("/api/v1/products", params=params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_get_one_product_returns_full_details(api):
    response = await api.get("/api/v1/products/LAP-0001")
    body = response.json()
    assert response.status_code == 200
    assert body["name"] == "Aero Lite 14" and body["brand"] == "Aerion"
    assert body["specifications"] == BY_ID["LAP-0001"]["specifications"]
    assert body["features"] == BY_ID["LAP-0001"]["features"]
    assert Decimal(str(body["price"])) == Decimal("24990.00")
    assert {"created_at", "updated_at"} <= set(body)


async def test_product_id_lookup_ignores_case(api):
    assert (await api.get("/api/v1/products/lap-0001")).status_code == 200


async def test_unknown_product_is_404(api):
    response = await api.get("/api/v1/products/LAP-9999")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_unrated_product_is_returned_with_null_rating(api):
    unrated_id = next(r["product_id"] for r in RECORDS if r["rating"] is None)
    body = (await api.get(f"/api/v1/products/{unrated_id}")).json()
    assert body["rating"] is None and body["rating_count"] == 0


async def test_discontinued_and_out_of_stock_products_are_visible_not_hidden(api):
    body = (await api.get("/api/v1/products/LAP-0045")).json()  # Nord Study 13
    assert body["availability"] == "discontinued"

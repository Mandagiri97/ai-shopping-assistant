import logging


async def test_generates_request_id_when_absent(client):
    response = await client.get("/health")
    rid = response.headers["X-Request-ID"]
    assert len(rid) == 32  # uuid4 hex


async def test_request_ids_are_unique_per_request(client):
    a = await client.get("/health")
    b = await client.get("/health")
    assert a.headers["X-Request-ID"] != b.headers["X-Request-ID"]


async def test_echoes_valid_client_supplied_request_id(client):
    response = await client.get("/health", headers={"X-Request-ID": "trace-abc.123"})
    assert response.headers["X-Request-ID"] == "trace-abc.123"


async def test_replaces_unsafe_client_supplied_request_id(client):
    response = await client.get("/health", headers={"X-Request-ID": "bad id with spaces!"})
    assert response.headers["X-Request-ID"] != "bad id with spaces!"
    assert len(response.headers["X-Request-ID"]) == 32


async def test_request_completion_is_logged_without_query_string(client, caplog):
    with caplog.at_level(logging.INFO, logger="app.core.middleware"):
        await client.get("/does-not-exist?email=a@b.com")
    record = next(r for r in caplog.records if r.message == "request_completed")
    assert record.path == "/does-not-exist"
    assert record.status_code == 404
    assert record.method == "GET"
    assert record.duration_ms >= 0
    assert "email" not in str(record.__dict__)

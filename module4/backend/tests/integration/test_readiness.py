"""Readiness / liveness behaviour using a stand-in database (no real PostgreSQL needed)."""
import logging

import pytest

from app.api.dependencies import SessionDep


class FakeDatabase:
    def __init__(self, error: Exception | None = None):
        self.error = error

    async def check(self):
        if self.error:
            raise self.error


async def test_ready_is_503_when_database_not_configured(client):
    response = await client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "checks": {"database": "not_configured"}}


async def test_ready_is_200_when_database_answers(app, client):
    app.state.db = FakeDatabase()
    response = await client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}


@pytest.mark.parametrize("error", [RuntimeError("password=hunter2 host=10.0.0.5"), TimeoutError()])
async def test_ready_is_503_when_database_fails_without_leaking(app, client, caplog, error):
    app.state.db = FakeDatabase(error)
    with caplog.at_level(logging.WARNING, logger="app.api.health"):
        response = await client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "checks": {"database": "unavailable"}}
    assert "hunter2" not in response.text and "10.0.0.5" not in response.text
    record = next(r for r in caplog.records if r.message == "readiness_database_check_failed")
    assert record.error_type == type(error).__name__
    assert "hunter2" not in str(record.__dict__)


async def test_liveness_does_not_depend_on_the_database(app, client):
    app.state.db = FakeDatabase(RuntimeError("db down"))
    assert (await client.get("/health")).status_code == 200


async def test_session_dependency_returns_503_when_database_not_configured(app, client):
    @app.get("/__test/needs-session")
    async def _needs_session(session: SessionDep):
        return {"ok": True}

    response = await client.get("/__test/needs-session")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"

import logging

from fastapi import APIRouter, Response

from app import __version__
from app.api.dependencies import DatabaseOptDep
from app.core.dependencies import SettingsDep
from app.schemas.health import HealthResponse, ReadinessResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness check")
async def health(settings: SettingsDep) -> HealthResponse:
    """Is the process up? Deliberately independent of the database: if Postgres is down,
    restarting this process would not help, so liveness must not fail because of it."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=__version__,
        environment=settings.app_env,
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse}},
    summary="Readiness check",
)
async def ready(response: Response, db: DatabaseOptDep) -> ReadinessResponse:
    """Can this instance serve traffic? 200 only if the database answers; otherwise 503."""
    if db is None:
        database = "not_configured"
    else:
        try:
            await db.check()
            database = "ok"
        except Exception as exc:  # noqa: BLE001 - any failure means "not ready"
            # Log the exception type only: messages can contain hostnames or credentials.
            logger.warning("readiness_database_check_failed", extra={"error_type": type(exc).__name__})
            database = "unavailable"

    is_ready = database == "ok"
    if not is_ready:
        response.status_code = 503
    return ReadinessResponse(
        status="ready" if is_ready else "not_ready", checks={"database": database}
    )

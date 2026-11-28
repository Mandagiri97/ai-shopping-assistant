"""Application factory."""
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import __version__
from app.api import assistant, health, products, search
from app.core.config import Settings, get_settings
from app.core.database import Database
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestIDMiddleware

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info("startup", extra={"app_env": settings.app_env, "version": __version__})
        if settings.database_url is not None:
            app.state.db = Database.from_settings(settings)  # lazy: does not connect yet
            logger.info("database_engine_created", extra={"pool_size": settings.db_pool_size})
        else:
            logger.warning("database_not_configured")
        yield
        claude = getattr(app.state, "claude_client", None)
        if claude is not None and hasattr(claude, "aclose"):
            await claude.aclose()
        if app.state.db is not None:
            await app.state.db.dispose()
            logger.info("database_engine_disposed")
        logger.info("shutdown")

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        lifespan=lifespan,
        # No interactive docs in production.
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/openapi.json",
    )
    app.state.settings = settings
    app.state.db = None  # set during lifespan startup
    app.state.claude_client = None  # created lazily on the first assistant request (Module 5)

    app.add_middleware(RequestIDMiddleware)
    register_exception_handlers(app)
    app.include_router(health.router)
    app.include_router(products.router)
    app.include_router(search.router)
    app.include_router(assistant.router)
    return app

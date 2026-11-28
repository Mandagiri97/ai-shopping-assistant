"""Async database engine + session factory, owned by the application lifespan."""
import asyncio
import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app.core.config import Settings

logger = logging.getLogger(__name__)


class Database:
    """Wraps the engine (connection pool) and the session factory.

    Creating the engine does not connect: connections are opened lazily on first use, so the
    application can start while the database is down and /ready reports it honestly.
    """

    def __init__(
        self,
        url: str,
        *,
        echo: bool = False,
        pool_size: int = 5,
        max_overflow: int = 10,
        pool_timeout: float = 30.0,
        connect_timeout: float = 5.0,
    ) -> None:
        self.engine: AsyncEngine = create_async_engine(
            url,
            echo=echo,
            pool_size=pool_size,
            max_overflow=max_overflow,
            pool_timeout=pool_timeout,
            pool_pre_ping=True,  # discard connections the server closed while idle
            connect_args={
                "timeout": connect_timeout,
                "server_settings": {"application_name": "ai-shopping-assistant"},
            },
        )
        # expire_on_commit=False: objects stay readable after commit. With async, the default
        # would trigger a lazy refresh on attribute access, which raises MissingGreenlet.
        self.session_factory = async_sessionmaker(self.engine, expire_on_commit=False)

    @classmethod
    def from_settings(cls, settings: Settings) -> "Database":
        if settings.database_url is None:
            raise ValueError("DATABASE_URL is not configured")
        return cls(
            settings.database_url.get_secret_value(),
            echo=settings.db_echo,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            connect_timeout=settings.db_connect_timeout,
        )

    async def check(self, timeout: float = 2.0) -> None:
        """Round-trip to the database. Raises on failure or timeout."""

        async def _ping() -> None:
            async with self.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))

        await asyncio.wait_for(_ping(), timeout)

    async def dispose(self) -> None:
        """Close every pooled connection (called on application shutdown)."""
        await self.engine.dispose()

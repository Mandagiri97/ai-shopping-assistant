"""Dependencies that hand routes their database collaborators."""
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Database
from app.core.exceptions import ServiceUnavailableError
from app.repositories.product_repository import ProductRepository
from app.services.product_service import ProductService


def get_database_optional(request: Request) -> Database | None:
    return getattr(request.app.state, "db", None)


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """One session per request. It never commits implicitly: closing it rolls back anything
    uncommitted, so a use case must call `await session.commit()` deliberately."""
    db = get_database_optional(request)
    if db is None:
        raise ServiceUnavailableError("The database is not configured.")
    async with db.session_factory() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_db_session)]
DatabaseOptDep = Annotated[Database | None, Depends(get_database_optional)]


def get_product_repository(session: SessionDep) -> ProductRepository:
    return ProductRepository(session)


ProductRepoDep = Annotated[ProductRepository, Depends(get_product_repository)]


def get_product_service(repo: ProductRepoDep) -> ProductService:
    return ProductService(repo)


ProductServiceDep = Annotated[ProductService, Depends(get_product_service)]

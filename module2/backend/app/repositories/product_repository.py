"""All SQL for products lives here. Callers get ORM objects and domain errors, never raw SQL.

Transaction policy: the repository NEVER commits. It flushes (so constraints are checked and
server defaults are loaded) and the caller (a service / unit of work) decides when to commit.
"""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError
from app.models.product import Product
from app.schemas.product import Availability, ProductCreate, ProductUpdate

MAX_PAGE_SIZE = 200

# PostgreSQL SQLSTATE codes
_UNIQUE_VIOLATION = "23505"
_CHECK_VIOLATION = "23514"
_NOT_NULL_VIOLATION = "23502"


def translate_integrity_error(exc: IntegrityError) -> Exception:
    """Map a raw database constraint failure to a meaningful application error."""
    cause = getattr(exc.orig, "__cause__", None)
    sqlstate = getattr(exc.orig, "sqlstate", None) or getattr(cause, "sqlstate", None)
    constraint = getattr(cause, "constraint_name", None) or getattr(exc.orig, "constraint_name", None)

    if sqlstate == _UNIQUE_VIOLATION:
        if constraint == "pk_products":
            return ConflictError("A product with this product_id already exists.")
        if constraint == "uq_products_brand_name":
            return ConflictError("A product with this brand and name already exists.")
        return ConflictError()
    if sqlstate == _CHECK_VIOLATION:
        return BadRequestError(f"Product data violates database constraint '{constraint}'.")
    if sqlstate == _NOT_NULL_VIOLATION:
        return BadRequestError("A required product field is missing.")
    return exc


class ProductRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @asynccontextmanager
    async def _write(self) -> AsyncIterator[None]:
        """Run a write inside a SAVEPOINT so a constraint failure rolls back only this write.

        Without it, one failed INSERT would poison the caller's whole transaction.
        Note: SQLAlchemy expires loaded objects when a savepoint rolls back, so after a
        failed write, re-fetch instead of reusing previously loaded Product objects.
        """
        try:
            async with self._session.begin_nested():
                yield
                await self._session.flush()  # run the SQL now so errors surface here
        except IntegrityError as exc:
            raise translate_integrity_error(exc) from exc

    async def create(self, data: ProductCreate) -> Product:
        product = Product(**data.model_dump())
        async with self._write():
            self._session.add(product)
        return product

    async def get(self, product_id: str) -> Product | None:
        return await self._session.get(Product, product_id)

    async def list(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        category: str | None = None,
        brand: str | None = None,
        availability: Availability | str | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
    ) -> list[Product]:
        """Paginated, deterministic (ordered by product_id) listing with simple filters."""
        if not 1 <= limit <= MAX_PAGE_SIZE:
            raise ValueError(f"limit must be between 1 and {MAX_PAGE_SIZE}")
        if offset < 0:
            raise ValueError("offset must be >= 0")

        stmt = select(Product)
        if category is not None:
            stmt = stmt.where(Product.category == category.strip().lower())
        if brand is not None:
            stmt = stmt.where(Product.brand == brand)  # exact match; keeps ix_products_brand usable
        if availability is not None:
            value = availability.value if isinstance(availability, Availability) else availability
            stmt = stmt.where(Product.availability == value)
        if min_price is not None:
            stmt = stmt.where(Product.price >= min_price)
        if max_price is not None:
            stmt = stmt.where(Product.price <= max_price)

        result = await self._session.execute(
            stmt.order_by(Product.product_id).limit(limit).offset(offset)
        )
        return list(result.scalars().all())

    async def update(self, product_id: str, data: ProductUpdate) -> Product | None:
        """Apply only the fields that were explicitly sent. Returns None if not found."""
        product = await self.get(product_id)
        if product is None:
            return None
        changes = data.model_dump(exclude_unset=True)
        if not changes:
            return product
        async with self._write():
            for field, value in changes.items():
                setattr(product, field, value)  # whole-value assignment so JSONB changes are tracked
        return product

    async def delete(self, product_id: str) -> bool:
        """Returns True if a product was deleted, False if it did not exist."""
        product = await self.get(product_id)
        if product is None:
            return False
        async with self._write():
            await self._session.delete(product)
        return True

"""All SQL for products lives here. Callers get ORM objects and domain errors, never raw SQL.

Transaction policy: the repository NEVER commits. It flushes (so constraints are checked and
server defaults are loaded) and the caller (a service / unit of work) decides when to commit.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from decimal import Decimal

from sqlalchemy import Select, func, select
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

    @staticmethod
    def _apply_filters(
        stmt: Select,
        *,
        category: str | None = None,
        brand: str | None = None,
        availability: Availability | str | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
    ) -> Select:
        """The one place filter semantics live, shared by list() and count()."""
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
        return stmt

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

        stmt = self._apply_filters(
            select(Product),
            category=category,
            brand=brand,
            availability=availability,
            min_price=min_price,
            max_price=max_price,
        )

        result = await self._session.execute(
            stmt.order_by(Product.product_id).limit(limit).offset(offset)
        )
        return list(result.scalars().all())

    # ------------------------------------------------------------ lookup by IDs (Module 4)
    async def list_by_ids(
        self,
        product_ids: Sequence[str],
        *,
        category: str | None = None,
        brand: str | None = None,
        availability: Availability | str | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
    ) -> list[Product]:
        """The products among product_ids that also satisfy the filters (same semantics as list()).

        IDs that do not exist, or fail a filter, are simply absent from the result.
        """
        if not product_ids:
            return []
        stmt = self._apply_filters(
            select(Product).where(Product.product_id.in_(list(product_ids))),
            category=category,
            brand=brand,
            availability=availability,
            min_price=min_price,
            max_price=max_price,
        )
        result = await self._session.execute(stmt.order_by(Product.product_id))
        return list(result.scalars().all())

    # ------------------------------------------------------------ counting (Module 3)
    async def count(
        self,
        *,
        category: str | None = None,
        brand: str | None = None,
        availability: Availability | str | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
    ) -> int:
        """Number of products matching the same filters as list() (ignores paging)."""
        stmt = self._apply_filters(
            select(func.count()).select_from(Product),
            category=category,
            brand=brand,
            availability=availability,
            min_price=min_price,
            max_price=max_price,
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def count_grouped(self, field: str) -> dict[str, int]:
        """Counts per distinct value of 'category', 'brand' or 'availability'."""
        columns = {
            "category": Product.category,
            "brand": Product.brand,
            "availability": Product.availability,
        }
        if field not in columns:
            raise ValueError(f"cannot group by {field!r}; choose one of {sorted(columns)}")
        column = columns[field]
        result = await self._session.execute(select(column, func.count()).group_by(column))
        return {value: int(total) for value, total in result.all()}

    async def count_unrated(self) -> int:
        """Products with no rating yet (rating IS NULL)."""
        stmt = select(func.count()).select_from(Product).where(Product.rating.is_(None))
        return int((await self._session.execute(stmt)).scalar_one())

    async def find_brand(self, name: str) -> str | None:
        """The stored spelling of a brand, matched case-insensitively (None if no such brand)."""
        stmt = select(Product.brand).where(func.lower(Product.brand) == name.strip().lower()).limit(1)
        return (await self._session.execute(stmt)).scalar_one_or_none()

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

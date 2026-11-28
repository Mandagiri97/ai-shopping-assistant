"""Product use cases: listing/filtering and lookup. Business rules live here, not in the routes.

The service depends on ProductRepository only (never on FastAPI or SQL), so it is easy to test
with a fake repository.
"""
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from app.core.exceptions import BadRequestError, NotFoundError
from app.models.product import Product
from app.repositories.product_repository import MAX_PAGE_SIZE, ProductRepository
from app.schemas.product import Availability


@dataclass(frozen=True)
class ProductPage:
    items: list[Product]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class CatalogueSummary:
    """Record counts, used to verify the database after seeding."""

    total: int
    by_category: dict[str, int]
    by_availability: dict[str, int]
    unrated: int


class ProductService:
    def __init__(self, repository: ProductRepository) -> None:
        self._repo = repository

    async def list_products(
        self,
        *,
        category: str | None = None,
        brand: str | None = None,
        availability: Availability | str | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ProductPage:
        """Filtered, paginated listing plus the total number of matches.

        Rules added on top of the repository: prices cannot be negative, min_price cannot exceed
        max_price, and the brand is matched case-insensitively ("dell" finds "Dell").
        """
        if not 1 <= limit <= MAX_PAGE_SIZE:
            raise BadRequestError(f"limit must be between 1 and {MAX_PAGE_SIZE}.")
        if offset < 0:
            raise BadRequestError("offset must be 0 or greater.")
        if (min_price is not None and min_price < 0) or (max_price is not None and max_price < 0):
            raise BadRequestError("Prices cannot be negative.")
        if min_price is not None and max_price is not None and min_price > max_price:
            raise BadRequestError("min_price cannot be greater than max_price.")

        if brand is not None:
            canonical = await self._repo.find_brand(brand)
            if canonical is None:  # no such brand, so nothing can match
                return ProductPage(items=[], total=0, limit=limit, offset=offset)
            brand = canonical  # exact stored spelling keeps the brand index usable

        filters = {
            "category": category,
            "brand": brand,
            "availability": availability,
            "min_price": min_price,
            "max_price": max_price,
        }
        total = await self._repo.count(**filters)
        items = await self._repo.list(limit=limit, offset=offset, **filters)
        return ProductPage(items=items, total=total, limit=limit, offset=offset)

    async def get_many(
        self,
        product_ids: Sequence[str],
        *,
        category: str | None = None,
        brand: str | None = None,
        availability: Availability | str | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
    ) -> list[Product]:
        """Current PostgreSQL rows for these IDs that also match the filters (Module 4).

        Unknown IDs and non-matching products are omitted, not errors. Same price and brand
        rules as list_products(). Rows come back ordered by product_id; callers re-order.
        """
        if (min_price is not None and min_price < 0) or (max_price is not None and max_price < 0):
            raise BadRequestError("Prices cannot be negative.")
        if min_price is not None and max_price is not None and min_price > max_price:
            raise BadRequestError("min_price cannot be greater than max_price.")
        ids = list(dict.fromkeys(i.strip().upper() for i in product_ids if isinstance(i, str) and i.strip()))
        if not ids:
            return []
        if brand is not None:
            canonical = await self._repo.find_brand(brand)
            if canonical is None:
                return []
            brand = canonical
        return await self._repo.list_by_ids(
            ids,
            category=category,
            brand=brand,
            availability=availability,
            min_price=min_price,
            max_price=max_price,
        )

    async def resolve_brand(self, name: str) -> str | None:
        """Canonical stored spelling of a brand, or None if the catalogue has no such brand (Module 5)."""
        if not isinstance(name, str) or not name.strip():
            return None
        return await self._repo.find_brand(name)

    async def category_names(self) -> list[str]:
        """Categories that currently exist in the catalogue, sorted (Module 5)."""
        return sorted(await self._repo.count_grouped("category"))

    async def get_product(self, product_id: str) -> Product:
        product = await self._repo.get(product_id.strip().upper())
        if product is None:
            raise NotFoundError(f"Product {product_id.strip()} was not found.")
        return product

    async def catalogue_summary(self) -> CatalogueSummary:
        return CatalogueSummary(
            total=await self._repo.count(),
            by_category=await self._repo.count_grouped("category"),
            by_availability=await self._repo.count_grouped("availability"),
            unrated=await self._repo.count_unrated(),
        )

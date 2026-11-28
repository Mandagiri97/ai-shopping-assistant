"""Small in-memory stand-in for ProductRepository, for fast unit tests without a database."""
from decimal import Decimal
from types import SimpleNamespace

from app.schemas.product import ProductCreate, ProductUpdate


class FakeProductRepository:
    def __init__(self) -> None:
        self.rows: dict[str, SimpleNamespace] = {}
        self.writes: list[tuple[str, str]] = []  # ("create" | "update", product_id)

    # --- the methods the seeder uses
    async def get(self, product_id):
        return self.rows.get(product_id)

    async def create(self, data: ProductCreate):
        row = SimpleNamespace(**data.model_dump())
        self.rows[data.product_id] = row
        self.writes.append(("create", data.product_id))
        return row

    async def update(self, product_id, data: ProductUpdate):
        row = self.rows.get(product_id)
        if row is None:
            return None
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(row, field, value)
        self.writes.append(("update", product_id))
        return row

    # --- the methods ProductService uses
    def _filtered(self, category=None, brand=None, availability=None, min_price=None, max_price=None):
        value = getattr(availability, "value", availability)
        rows = sorted(self.rows.values(), key=lambda r: r.product_id)
        return [
            r
            for r in rows
            if (category is None or r.category == category.strip().lower())
            and (brand is None or r.brand == brand)
            and (value is None or r.availability == value)
            and (min_price is None or r.price >= Decimal(min_price))
            and (max_price is None or r.price <= Decimal(max_price))
        ]

    async def list(self, *, limit=50, offset=0, **filters):
        return self._filtered(**filters)[offset : offset + limit]

    async def list_by_ids(self, product_ids, **filters):
        wanted = set(product_ids)
        return [r for r in self._filtered(**filters) if r.product_id in wanted]

    async def count(self, **filters):
        return len(self._filtered(**filters))

    async def count_grouped(self, field):
        counts: dict[str, int] = {}
        for row in self.rows.values():
            counts[getattr(row, field)] = counts.get(getattr(row, field), 0) + 1
        return counts

    async def count_unrated(self):
        return sum(1 for r in self.rows.values() if r.rating is None)

    async def find_brand(self, name):
        for row in self.rows.values():
            if row.brand.lower() == name.strip().lower():
                return row.brand
        return None

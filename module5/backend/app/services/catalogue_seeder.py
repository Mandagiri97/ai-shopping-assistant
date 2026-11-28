"""Idempotent loading of the synthetic catalogue through ProductRepository.

Idempotent means: running it again changes nothing. Each product is looked up by its business key
(product_id) and is created if missing, updated only if a field differs, and skipped otherwise.
The primary key and UNIQUE(brand, name) remain the database-level safety net against duplicates.

Like the repository, the seeder never commits: the caller (the CLI script or a test) decides.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.catalogue import EXPECTED_CATEGORY_COUNTS, Record, catalogue_stats
from app.schemas.product import ProductCreate, ProductUpdate
from app.services.product_service import CatalogueSummary

logger = logging.getLogger(__name__)

COMPARED_FIELDS = (
    "name", "description", "category", "brand", "price",
    "specifications", "features", "rating", "rating_count", "availability",
)  # fmt: skip


class SeedRepository(Protocol):
    """The part of ProductRepository the seeder needs (lets tests use an in-memory fake)."""

    async def get(self, product_id: str) -> Any | None: ...
    async def create(self, data: ProductCreate) -> Any: ...
    async def update(self, product_id: str, data: ProductUpdate) -> Any | None: ...


@dataclass
class SeedReport:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    updated_ids: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.created + self.updated + self.unchanged


def to_product_create(record: Record) -> ProductCreate:
    """Validate one plain catalogue record with the same schema real data goes through."""
    return ProductCreate(**record)


def diff_fields(existing: Any, desired: ProductCreate) -> dict[str, Any]:
    """Fields whose stored value differs from the catalogue definition (empty = in sync)."""
    return {
        name: getattr(desired, name)
        for name in COMPARED_FIELDS
        if getattr(existing, name) != getattr(desired, name)
    }


class CatalogueSeeder:
    def __init__(self, repository: SeedRepository) -> None:
        self._repo = repository

    async def seed(self, products: Sequence[ProductCreate], *, dry_run: bool = False) -> SeedReport:
        """Create missing products, update changed ones, skip identical ones.

        With dry_run=True nothing is written; the report says what would happen.
        """
        report = SeedReport()
        for desired in products:
            existing = await self._repo.get(desired.product_id)
            if existing is None:
                if not dry_run:
                    await self._repo.create(desired)
                report.created += 1
                continue
            changes = diff_fields(existing, desired)
            if not changes:
                report.unchanged += 1
                continue
            if not dry_run:
                await self._repo.update(desired.product_id, ProductUpdate(**changes))
            report.updated += 1
            report.updated_ids.append(desired.product_id)
        logger.info(
            "catalogue_seeded",
            extra={
                "created_count": report.created,
                "updated": report.updated,
                "unchanged": report.unchanged,
                "dry_run": dry_run,
            },
        )
        return report


def verify_catalogue(summary: CatalogueSummary, records: list[Record]) -> list[str]:
    """Compare database counts with what the catalogue defines. Returns problems (empty = OK)."""
    expected = catalogue_stats(records)
    problems: list[str] = []
    if summary.total != expected["total"]:
        problems.append(f"total products: database has {summary.total}, expected {expected['total']}")
    for category, count in EXPECTED_CATEGORY_COUNTS.items():
        actual = summary.by_category.get(category, 0)
        if actual != count:
            problems.append(f"category '{category}': database has {actual}, expected {count}")
    for category in sorted(set(summary.by_category) - set(EXPECTED_CATEGORY_COUNTS)):
        problems.append(f"unexpected category '{category}' ({summary.by_category[category]} products)")
    for availability in ("in_stock", "out_of_stock", "discontinued"):
        want = expected["by_availability"].get(availability, 0)
        actual = summary.by_availability.get(availability, 0)
        if actual != want:
            problems.append(f"availability '{availability}': database has {actual}, expected {want}")
    if summary.unrated != expected["unrated"]:
        problems.append(f"unrated products: database has {summary.unrated}, expected {expected['unrated']}")
    return problems


def render_summary(summary: CatalogueSummary) -> str:
    """Plain-text table for the CLI."""
    lines = [f"  total products : {summary.total}", "  by category    :"]
    lines += [f"    {name:<12} {count}" for name, count in sorted(summary.by_category.items())]
    lines.append("  by availability:")
    lines += [f"    {name:<12} {count}" for name, count in sorted(summary.by_availability.items())]
    lines.append(f"  unrated        : {summary.unrated}")
    return "\n".join(lines)


__all__ = [
    "CatalogueSeeder",
    "SeedReport",
    "diff_fields",
    "render_summary",
    "to_product_create",
    "verify_catalogue",
]

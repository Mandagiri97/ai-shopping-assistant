"""The synthetic product catalogue (150 products), as plain, deterministic data.

Nothing here touches the database or Pydantic; see ``app.services.catalogue_seeder``.
"""
from app.catalogue._common import Record
from app.catalogue.headphones import build_headphones
from app.catalogue.laptops import build_laptops
from app.catalogue.smartphones import build_smartphones
from app.catalogue.smartwatches import build_smartwatches
from app.catalogue.stats import catalogue_stats

# What the requirements ask for. Tests assert the built catalogue matches this.
EXPECTED_CATEGORY_COUNTS: dict[str, int] = {
    "laptop": 60,
    "smartphone": 40,
    "headphones": 25,
    "smartwatch": 25,
}


def build_catalogue_records() -> list[Record]:
    """All 150 records, in a fixed order (laptops, phones, headphones, watches)."""
    return [*build_laptops(), *build_smartphones(), *build_headphones(), *build_smartwatches()]


__all__ = ["EXPECTED_CATEGORY_COUNTS", "Record", "build_catalogue_records", "catalogue_stats"]

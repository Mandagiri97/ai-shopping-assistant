"""Counting helpers shared by the seed script, the verifier and the tests (standard library only)."""
from __future__ import annotations

from collections import Counter
from typing import Any

from app.catalogue._common import Record


def catalogue_stats(records: list[Record]) -> dict[str, Any]:
    """Counts that the database must reproduce after seeding."""
    return {
        "total": len(records),
        "by_category": dict(Counter(r["category"] for r in records)),
        "by_availability": dict(Counter(r["availability"] for r in records)),
        "unrated": sum(1 for r in records if r["rating"] is None),
    }

"""ContextBuilder: converts retrieved PostgreSQL product rows into a compact, structured context.

Rules enforced here:
  * Input rows come from HybridRetrievalService, i.e. PostgreSQL. ChromaDB metadata is never used.
  * Only fields that are actually present are emitted (no nulls, no empty lists, no invented keys).
  * Every product is its own JSON object with its product_id, so the model can cite it and the
    validator can check the citation.
  * Size is bounded (`max_chars`): descriptions and specifications are trimmed first, then whole
    products are dropped from the END of the relevance order. Which ones were dropped is reported.
  * The similarity score is not sent to the model: it adds nothing the model may rely on.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from app.llm.errors import ContextBuildError

logger = logging.getLogger(__name__)

MAX_DESCRIPTION_CHARS = 300
MAX_FEATURES = 8
MAX_FEATURE_CHARS = 100
MAX_SPEC_KEYS = 20
MAX_SPEC_VALUE_CHARS = 120
COMPACT_SPEC_KEYS = 10
_WRAPPER_OVERHEAD = len('{"products":[]}')


@dataclass(frozen=True)
class ProductContext:
    text: str  # JSON string handed to the model
    products: dict[str, Any]  # product_id -> PostgreSQL row, for exactly the products in `text`
    included_ids: list[str]  # in relevance order
    omitted_ids: list[str]  # retrieved but cut by the size limit
    truncated: bool

    @property
    def size(self) -> int:
        return len(self.text)


def format_price(value: Any) -> str:
    """'54990.00': exact decimal text, two places. Raises ValueError for anything else."""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("price is not a number") from exc
    if not number.is_finite() or number <= 0:
        raise ValueError("price must be a positive number")
    return format(number.quantize(Decimal("0.01")), "f")


def _trim(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _plain(value: Any) -> Any:
    """JSON-friendly copy of a specification value, or None if there is nothing to show."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, str):
        return _trim(value, MAX_SPEC_VALUE_CHARS) or None
    if isinstance(value, (list, tuple)):
        items = [p for p in (_plain(v) for v in value) if p is not None]
        return items[:10] or None
    if isinstance(value, dict):
        items = {str(k): p for k, v in value.items() if (p := _plain(v)) is not None}
        return items or None
    return _trim(str(value), MAX_SPEC_VALUE_CHARS) or None


def clean_specifications(specs: Any, *, limit: int = MAX_SPEC_KEYS) -> dict[str, Any]:
    if not isinstance(specs, dict):
        return {}
    out: dict[str, Any] = {}
    for key in sorted(specs, key=str):
        value = _plain(specs[key])
        if value is not None:
            out[str(key)] = value
        if len(out) >= limit:
            break
    return out


def product_record(row: Any, *, compact: bool = False) -> dict[str, Any]:
    """One product as a plain dict containing only fields that exist in the database row."""
    try:
        record: dict[str, Any] = {
            "product_id": str(row.product_id),
            "name": str(row.name),
            "brand": str(row.brand),
            "category": str(row.category),
            "price_inr": format_price(row.price),
            "availability": str(getattr(row.availability, "value", row.availability)),
        }
    except (AttributeError, ValueError) as exc:
        raise ContextBuildError() from exc
    if not all(record.values()):
        raise ContextBuildError()
    rating = getattr(row, "rating", None)
    if rating is not None:
        record["rating"] = format(Decimal(str(rating)), "f")
        count = getattr(row, "rating_count", 0)
        if isinstance(count, int) and count > 0:
            record["rating_count"] = count
    specs = clean_specifications(getattr(row, "specifications", None), limit=COMPACT_SPEC_KEYS if compact else MAX_SPEC_KEYS)
    if specs:
        record["specifications"] = specs
    features = [_trim(f, MAX_FEATURE_CHARS) for f in (getattr(row, "features", None) or []) if isinstance(f, str) and f.strip()]
    if features:
        record["features"] = features[: 4 if compact else MAX_FEATURES]
    description = getattr(row, "description", None)
    if not compact and isinstance(description, str) and description.strip():
        record["description"] = _trim(description, MAX_DESCRIPTION_CHARS)
    return record


def _dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


class ContextBuilder:
    def __init__(self, *, max_chars: int = 12000) -> None:
        if max_chars < 500:
            raise ValueError("max_chars is too small to hold a product")
        self._max_chars = max_chars

    def build(self, rows: Iterable[Any]) -> ProductContext:
        rows = list(rows)
        items: list[str] = []
        included: dict[str, Any] = {}
        omitted: list[str] = []
        used = _WRAPPER_OVERHEAD

        for row in rows:
            record = product_record(row)
            rendered = _dump(record)
            if used + len(rendered) + (1 if items else 0) > self._max_chars:
                rendered = _dump(product_record(row, compact=True))  # second chance: trimmed down
            cost = len(rendered) + (1 if items else 0)
            if used + cost > self._max_chars:
                omitted.append(record["product_id"])
                continue
            pid = record["product_id"]
            if pid in included:  # a duplicate would only waste tokens
                continue
            items.append(rendered)
            included[pid] = row
            used += cost

        if rows and not items:
            raise ContextBuildError("The product information is too large to prepare.")
        text = '{"products":[' + ",".join(items) + "]}"
        if omitted:
            logger.info("context_truncated", extra={"included": len(items), "omitted": len(omitted), "context_chars": len(text)})
        return ProductContext(
            text=text,
            products=included,
            included_ids=list(included),
            omitted_ids=omitted,
            truncated=bool(omitted),
        )

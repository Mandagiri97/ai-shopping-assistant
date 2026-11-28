"""Builds the searchable text of a product (what gets embedded) and its change-detection hash.

Only descriptive content is used: name, brand, category, description, features and
specifications. Price, availability and rating are left out on purpose: they change often and
PostgreSQL answers them exactly, so they must never be baked into the index.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any


def _humanize(key: str) -> str:
    return key.replace("_", " ").strip()


def _render(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple)):
        parts = [r for r in (_render(v) for v in value) if r]
        return ", ".join(parts) or None
    if isinstance(value, dict):
        return json.dumps(value, sort_keys=True, ensure_ascii=False)
    text = str(value).strip()
    return text or None


def build_product_text(product: Any) -> str:
    """Deterministic text for one product (works with ORM rows or any object with the same fields)."""
    parts = [
        f"{product.name} by {product.brand}.",
        f"Category: {product.category}.",
        str(product.description).strip(),
    ]
    features = [f.strip() for f in (product.features or []) if isinstance(f, str) and f.strip()]
    if features:
        parts.append("Features: " + "; ".join(features) + ".")
    specs = []
    for key in sorted((product.specifications or {})):
        rendered = _render(product.specifications[key])
        if rendered is not None:
            specs.append(f"{_humanize(key)}: {rendered}")
    if specs:
        parts.append("Specifications: " + "; ".join(specs) + ".")
    return " ".join(p for p in parts if p)


def content_hash(text: str, category: str, brand: str) -> str:
    """Changes whenever anything stored in the index for this product would change."""
    payload = "\x1f".join((text, category, brand))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

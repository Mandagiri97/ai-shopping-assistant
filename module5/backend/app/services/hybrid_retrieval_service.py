"""Hybrid retrieval: semantic candidates from ChromaDB, exact filtering and facts from PostgreSQL.

Rules enforced here:
  * ChromaDB only proposes candidate IDs and similarity scores.
  * Every candidate is re-read from PostgreSQL with the exact filters applied, so prices and
    availability are always current and deleted/stale index entries simply disappear.
  * The semantic order is preserved; the relevance score is the cosine similarity ChromaDB
    reported (nothing is invented or re-weighted). Ties are already stable (nearest first).
  * If filters remove too many candidates, the candidate pool is widened (x4, up to the whole
    index) until top_k matches are found or the index is exhausted.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from app.core.exceptions import BadRequestError
from app.services.semantic_retrieval_service import MAX_SEMANTIC_RESULTS, SemanticRetrievalService

logger = logging.getLogger(__name__)

MAX_TOP_K = 100
EMPTY_INDEX_WARNING = (
    "The product index is empty, so no semantic search is possible. "
    "Run: python -m scripts.index_products"
)


class ProductLookup(Protocol):
    """The part of ProductService this service needs."""

    async def get_many(self, product_ids: list[str], **filters: Any) -> list[Any]: ...


@dataclass(frozen=True)
class SearchHit:
    product: Any  # ORM row loaded from PostgreSQL
    similarity: float
    rank: int  # 1-based position after filtering


@dataclass(frozen=True)
class HybridSearchResult:
    items: list[SearchHit]
    total: int  # number of items returned (at most top_k)
    top_k: int
    candidates_considered: int  # semantic candidates examined before filtering
    warnings: list[str] = field(default_factory=list)


class HybridRetrievalService:
    def __init__(
        self,
        semantic: SemanticRetrievalService,
        products: ProductLookup,
        *,
        default_top_k: int = 10,
        candidate_pool: int = 100,
    ) -> None:
        self._semantic = semantic
        self._products = products
        self._default_top_k = default_top_k
        self._candidate_pool = candidate_pool

    async def search(
        self,
        query: str,
        *,
        category: str | None = None,
        brand: str | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        availability: Any | None = None,
        top_k: int | None = None,
    ) -> HybridSearchResult:
        top_k = self._default_top_k if top_k is None else top_k
        if isinstance(top_k, bool) or not isinstance(top_k, int) or not 1 <= top_k <= MAX_TOP_K:
            raise BadRequestError(f"top_k must be an integer between 1 and {MAX_TOP_K}.")
        filters = {
            "category": category,
            "brand": brand,
            "min_price": min_price,
            "max_price": max_price,
            "availability": availability,
        }
        vector = await self._semantic.embed_query(query)  # also validates the query
        indexed = await self._semantic.index_size()
        if indexed == 0:
            logger.warning("search_on_empty_index")
            return HybridSearchResult([], 0, top_k, 0, [EMPTY_INDEX_WARNING])

        ceiling = min(indexed, MAX_SEMANTIC_RESULTS)
        pool = min(max(top_k * 5, self._candidate_pool), ceiling)
        while True:
            hits = await self._semantic.search_by_vector(vector, limit=pool)
            ids = list(dict.fromkeys(h.product_id for h in hits))  # no duplicates, order kept
            rows = await self._products.get_many(ids, **filters)
            by_id = {row.product_id: row for row in rows}
            matched = [(by_id[h.product_id], h.similarity) for h in _unique(hits) if h.product_id in by_id]
            if len(matched) >= top_k or pool >= ceiling:
                break
            pool = min(pool * 4, ceiling)

        items = [
            SearchHit(product=row, similarity=sim, rank=rank)
            for rank, (row, sim) in enumerate(matched[:top_k], start=1)
        ]
        logger.info(
            "hybrid_search",
            extra={
                "candidates": len(ids),
                "excluded": len(ids) - len(matched),
                "returned": len(items),
                "top_k": top_k,
            },
        )
        return HybridSearchResult(items, len(items), top_k, len(ids))


def _unique(hits):
    seen: set[str] = set()
    for hit in hits:
        if hit.product_id not in seen:
            seen.add(hit.product_id)
            yield hit

"""Semantic search over the vector index. Returns IDs and similarity scores only.

It never builds product records: facts (price, stock, specs) must be loaded from PostgreSQL.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

from app.core.exceptions import BadRequestError
from app.vectorstore.errors import InvalidTextError
from app.vectorstore.types import Embedder, VectorStore

MAX_QUERY_LENGTH = 500
MAX_SEMANTIC_RESULTS = 1000


@dataclass(frozen=True)
class SemanticHit:
    product_id: str
    similarity: float
    rank: int  # 1 = most similar


class SemanticRetrievalService:
    def __init__(self, embedder: Embedder, store: VectorStore, *, default_top_k: int = 10) -> None:
        self._embedder = embedder
        self._store = store
        self._default_top_k = default_top_k

    @staticmethod
    def clean_query(query: str) -> str:
        if not isinstance(query, str) or not query.strip():
            raise InvalidTextError("The search query must not be empty.")
        cleaned = query.strip()
        if len(cleaned) > MAX_QUERY_LENGTH:
            raise InvalidTextError(f"The search query is too long (maximum {MAX_QUERY_LENGTH} characters).")
        return cleaned

    @staticmethod
    def check_limit(limit: int) -> int:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_SEMANTIC_RESULTS:
            raise BadRequestError(f"top_k must be an integer between 1 and {MAX_SEMANTIC_RESULTS}.")
        return limit

    async def index_size(self) -> int:
        return await asyncio.to_thread(self._store.count)

    async def embed_query(self, query: str) -> list[float]:
        return await asyncio.to_thread(self._embedder.embed_query, self.clean_query(query))

    async def search_by_vector(self, vector: list[float], *, limit: int) -> list[SemanticHit]:
        self.check_limit(limit)
        hits = await asyncio.to_thread(self._store.query, vector, limit)
        return [SemanticHit(h.product_id, h.similarity, rank) for rank, h in enumerate(hits, start=1)]

    async def search(self, query: str, *, top_k: int | None = None) -> list[SemanticHit]:
        limit = self.check_limit(self._default_top_k if top_k is None else top_k)
        vector = await self.embed_query(query)
        return await self.search_by_vector(vector, limit=limit)

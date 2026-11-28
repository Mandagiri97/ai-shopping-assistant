"""Interfaces and small value types shared by the embedding and vector-store code.

Services depend on these Protocols, never on SentenceTransformers or ChromaDB directly, so unit
tests can use light in-memory fakes (no model download, no external service).
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class IndexedDocument:
    """What is written to the vector index for one product.

    Only the searchable text, its embedding and two descriptive tags travel to the index.
    Price, stock, rating and specifications are deliberately absent: PostgreSQL owns them.
    """

    product_id: str
    text: str
    embedding: Sequence[float]
    category: str
    brand: str
    content_hash: str  # index bookkeeping: lets re-indexing skip unchanged products


@dataclass(frozen=True)
class VectorHit:
    product_id: str
    similarity: float  # cosine similarity in [-1, 1]; higher is closer


class Embedder(Protocol):
    model_name: str

    @property
    def dimension(self) -> int: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class VectorStore(Protocol):
    def count(self) -> int: ...

    def upsert(self, documents: Sequence[IndexedDocument]) -> None: ...

    def query(self, embedding: Sequence[float], n_results: int) -> list[VectorHit]: ...

    def get_hashes(self) -> dict[str, str | None]: ...

    def delete(self, product_ids: Sequence[str]) -> None: ...

    def reset(self) -> None: ...

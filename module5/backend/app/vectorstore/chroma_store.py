"""ChromaDB-backed product index (a retrieval index only: PostgreSQL stays the source of truth).

Stored per product: ID (= product_id), searchable text, embedding, and the tags category, brand
and content_hash. Prices, stock, ratings and specifications are never stored as metadata.
All methods are synchronous; async callers use asyncio.to_thread.
"""
from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from app.core.exceptions import AppError
from app.vectorstore.errors import VectorStoreError
from app.vectorstore.types import IndexedDocument, VectorHit

logger = logging.getLogger(__name__)

_PAGE_SIZE = 500


@contextmanager
def _guard(action: str) -> Iterator[None]:
    """Turn any ChromaDB failure into one VectorStoreError (type name logged, no internals leaked)."""
    try:
        yield
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.error("vector_store_error", extra={"action": action, "error_type": type(exc).__name__})
        raise VectorStoreError(f"The vector index could not {action}.") from exc


class ChromaProductStore:
    def __init__(self, client: Any, collection_name: str, *, embedding_model: str) -> None:
        self._client = client
        self._name = collection_name
        self._model = embedding_model
        self._collection: Any | None = None

    @classmethod
    def from_settings(cls, settings: Any, *, embedding_model: str) -> "ChromaProductStore":
        with _guard("open the persistent store"):
            import chromadb
            from chromadb.config import Settings as ChromaSettings

            path = Path(settings.chroma_persist_directory)
            path.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(
                path=str(path), settings=ChromaSettings(anonymized_telemetry=False)
            )
        return cls(client, settings.chroma_collection_name, embedding_model=embedding_model)

    # ------------------------------------------------------------------ collection
    def _open(self) -> Any:
        """Get the collection, creating it (cosine space) if needed, and check its embedding model."""
        with _guard("open the product collection"):
            try:
                collection = self._client.get_collection(name=self._name)
            except Exception:  # noqa: BLE001 - "not found" differs between chromadb versions
                collection = self._client.create_collection(
                    name=self._name,
                    metadata={"hnsw:space": "cosine", "embedding_model": self._model},
                )
        built_with = (getattr(collection, "metadata", None) or {}).get("embedding_model")
        if built_with not in (None, self._model):
            raise VectorStoreError(
                f"The index was built with embedding model '{built_with}' but EMBEDDING_MODEL is "
                f"'{self._model}'. Rebuild it: python -m scripts.index_products --rebuild"
            )
        return collection

    def _col(self) -> Any:
        if self._collection is None:
            self._collection = self._open()
        return self._collection

    # ------------------------------------------------------------------ operations
    def count(self) -> int:
        with _guard("count its entries"):
            return int(self._col().count())

    def upsert(self, documents: Sequence[IndexedDocument]) -> None:
        if not documents:
            return
        widths = {len(d.embedding) for d in documents}
        if len(widths) != 1:
            raise VectorStoreError("Embeddings in one batch must all have the same size.")
        with _guard("store product vectors"):
            self._col().upsert(
                ids=[d.product_id for d in documents],
                embeddings=[[float(x) for x in d.embedding] for d in documents],
                documents=[d.text for d in documents],
                metadatas=[
                    {"category": d.category, "brand": d.brand, "content_hash": d.content_hash}
                    for d in documents
                ],
            )

    def query(self, embedding: Sequence[float], n_results: int) -> list[VectorHit]:
        if n_results < 1:
            return []
        with _guard("run a similarity query"):
            collection = self._col()
            total = int(collection.count())
            if total == 0:
                return []
            result = collection.query(
                query_embeddings=[[float(x) for x in embedding]],
                n_results=min(n_results, total),
                include=["distances"],
            )
            ids = result["ids"][0]
            distances = result["distances"][0]
        hits: list[VectorHit] = []
        seen: set[str] = set()
        for product_id, distance in zip(ids, distances):
            if product_id in seen:
                continue
            seen.add(product_id)
            hits.append(VectorHit(product_id, max(-1.0, min(1.0, 1.0 - float(distance)))))
        return hits  # already nearest first

    def get_hashes(self) -> dict[str, str | None]:
        """{product_id: content_hash} for every indexed product (None if no hash was stored)."""
        found: dict[str, str | None] = {}
        with _guard("list its entries"):
            collection = self._col()
            offset = 0
            while True:
                page = collection.get(include=["metadatas"], limit=_PAGE_SIZE, offset=offset)
                ids = page["ids"]
                metadatas = page.get("metadatas") or [None] * len(ids)
                for product_id, meta in zip(ids, metadatas):
                    found[product_id] = (meta or {}).get("content_hash")
                if len(ids) < _PAGE_SIZE:
                    break
                offset += _PAGE_SIZE
        return found

    def delete(self, product_ids: Sequence[str]) -> None:
        if not product_ids:
            return
        with _guard("delete stale entries"):
            self._col().delete(ids=list(product_ids))  # unknown IDs are ignored by Chroma

    def reset(self) -> None:
        """Drop and recreate the (empty) collection. Touches only the vector index."""
        self._collection = None
        with _guard("reset the product collection"):
            try:
                self._client.delete_collection(name=self._name)
            except Exception:  # noqa: BLE001 - a missing collection is fine
                pass
        self._collection = self._open()

"""Indexes PostgreSQL products into the vector store. Read-only with respect to PostgreSQL.

Idempotent by construction: documents are keyed by product_id (upsert), and each document carries
a content hash, so a repeated run embeds only products whose indexed content changed.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.services.product_text import build_product_text, content_hash
from app.vectorstore.types import Embedder, IndexedDocument, VectorStore

logger = logging.getLogger(__name__)

DEFAULT_PAGE_SIZE = 200  # matches the repository's MAX_PAGE_SIZE


class ProductSource(Protocol):
    """The part of ProductService the indexer needs."""

    async def list_products(self, *, limit: int = 50, offset: int = 0, **filters: Any) -> Any: ...


@dataclass(frozen=True)
class _Doc:
    product_id: str
    text: str
    category: str
    brand: str
    hash: str


@dataclass
class IndexReport:
    total_products: int = 0
    embedded: int = 0
    unchanged: int = 0
    deleted_stale: int = 0
    failed: list[str] = field(default_factory=list)
    dry_run: bool = False

    @property
    def ok(self) -> bool:
        return not self.failed


@dataclass
class VerifyReport:
    db_count: int = 0
    index_count: int = 0
    missing: list[str] = field(default_factory=list)  # in PostgreSQL, not indexed
    outdated: list[str] = field(default_factory=list)  # indexed, but content changed since
    stale: list[str] = field(default_factory=list)  # indexed, no longer in PostgreSQL

    @property
    def ok(self) -> bool:
        return not (self.missing or self.outdated or self.stale)


def _batches(items: Sequence[Any], size: int):
    for start in range(0, len(items), size):
        yield items[start : start + size]


class ProductIndexer:
    def __init__(
        self,
        products: ProductSource,
        embedder: Embedder,
        store: VectorStore,
        *,
        batch_size: int = 32,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> None:
        if batch_size < 1 or page_size < 1:
            raise ValueError("batch_size and page_size must be at least 1")
        self._products = products
        self._embedder = embedder
        self._store = store
        self._batch_size = batch_size
        self._page_size = page_size

    async def _load_docs(self) -> list[_Doc]:
        docs: dict[str, _Doc] = {}
        offset = 0
        while True:
            page = await self._products.list_products(limit=self._page_size, offset=offset)
            for p in page.items:
                text = build_product_text(p)
                docs[p.product_id] = _Doc(
                    p.product_id, text, p.category, p.brand, content_hash(text, p.category, p.brand)
                )
            offset += self._page_size
            if not page.items or offset >= page.total:
                break
        return list(docs.values())

    async def index(self, *, dry_run: bool = False, force: bool = False) -> IndexReport:
        docs = await self._load_docs()
        existing = await asyncio.to_thread(self._store.get_hashes)
        wanted = {d.product_id for d in docs}
        todo = [d for d in docs if force or existing.get(d.product_id) != d.hash]
        stale = sorted(set(existing) - wanted)
        report = IndexReport(
            total_products=len(docs),
            embedded=len(todo),
            unchanged=len(docs) - len(todo),
            deleted_stale=len(stale),
            dry_run=dry_run,
        )
        logger.info(
            "indexing_started",
            extra={"products": len(docs), "to_embed": len(todo), "stale": len(stale), "dry_run": dry_run},
        )
        if dry_run:
            return report

        report.embedded = 0
        done = 0
        for batch in _batches(todo, self._batch_size):
            try:
                vectors = await asyncio.to_thread(self._embedder.embed_documents, [d.text for d in batch])
                await asyncio.to_thread(
                    self._store.upsert,
                    [
                        IndexedDocument(d.product_id, d.text, v, d.category, d.brand, d.hash)
                        for d, v in zip(batch, vectors)
                    ],
                )
            except Exception as exc:  # noqa: BLE001 - recorded and reported, never swallowed
                report.failed.extend(d.product_id for d in batch)
                logger.error(
                    "indexing_batch_failed",
                    extra={"batch_size": len(batch), "error_type": type(exc).__name__},
                )
                continue
            report.embedded += len(batch)
            done += len(batch)
            logger.info("indexing_progress", extra={"done": done, "total": len(todo)})

        if stale:
            try:
                for batch in _batches(stale, 200):
                    await asyncio.to_thread(self._store.delete, list(batch))
            except Exception as exc:  # noqa: BLE001
                report.failed.extend(stale)
                report.deleted_stale = 0
                logger.error("stale_delete_failed", extra={"error_type": type(exc).__name__})

        logger.info(
            "indexing_complete",
            extra={
                "embedded": report.embedded,
                "unchanged": report.unchanged,
                "deleted_stale": report.deleted_stale,
                "failed": len(report.failed),
            },
        )
        return report

    async def verify(self) -> VerifyReport:
        docs = await self._load_docs()
        existing = await asyncio.to_thread(self._store.get_hashes)
        by_id = {d.product_id: d for d in docs}
        return VerifyReport(
            db_count=len(docs),
            index_count=len(existing),
            missing=sorted(set(by_id) - set(existing)),
            outdated=sorted(i for i in by_id if i in existing and existing[i] != by_id[i].hash),
            stale=sorted(set(existing) - set(by_id)),
        )

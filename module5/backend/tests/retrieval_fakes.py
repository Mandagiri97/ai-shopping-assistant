"""Light fixtures for Module 4 tests: no model download, no external service."""
from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from app.vectorstore.errors import EmbeddingError, InvalidTextError
from app.vectorstore.types import IndexedDocument, VectorHit
from tests.fakes import FakeProductRepository


class HashingEmbedder:
    """Deterministic bag-of-words embedder: each word hashes to a stable dimension.

    Texts that share words get a high cosine similarity, which is enough to test ranking
    without a real model. sha256 (not hash()) keeps vectors identical across processes.
    """

    model_name = "fake-hashing-embedder"

    def __init__(self, dimension: int = 256) -> None:
        self._dimension = dimension
        self.document_calls: list[int] = []  # size of each embed_documents call
        self.query_calls = 0
        self.fail_on_call: int | None = None  # 1-based index of an embed_documents call to fail

    @property
    def dimension(self) -> int:
        return self._dimension

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self._dimension
        for token in re.findall(r"[a-z0-9]+", text.lower()):
            vec[int(hashlib.sha256(token.encode()).hexdigest(), 16) % self._dimension] += 1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self.document_calls.append(len(texts))
        if self.fail_on_call == len(self.document_calls):
            raise EmbeddingError("simulated embedding failure")
        if any(not isinstance(t, str) or not t.strip() for t in texts):
            raise InvalidTextError("blank text")
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        if not isinstance(text, str) or not text.strip():
            raise InvalidTextError("blank query")
        self.query_calls += 1
        return self._vector(text)


class InMemoryVectorStore:
    """Same contract as ChromaProductStore, brute-force cosine in a dict."""

    def __init__(self) -> None:
        self.docs: dict[str, IndexedDocument] = {}
        self.upsert_calls = 0

    def count(self) -> int:
        return len(self.docs)

    def upsert(self, documents: Sequence[IndexedDocument]) -> None:
        self.upsert_calls += 1
        for d in documents:
            self.docs[d.product_id] = d

    def query(self, embedding: Sequence[float], n_results: int) -> list[VectorHit]:
        if n_results < 1 or not self.docs:
            return []
        scored = [
            VectorHit(d.product_id, sum(a * b for a, b in zip(embedding, d.embedding)))
            for d in self.docs.values()
        ]
        scored.sort(key=lambda h: (-h.similarity, h.product_id))
        return scored[:n_results]

    def get_hashes(self) -> dict[str, str | None]:
        return {pid: d.content_hash for pid, d in self.docs.items()}

    def delete(self, product_ids: Sequence[str]) -> None:
        for pid in product_ids:
            self.docs.pop(pid, None)

    def reset(self) -> None:
        self.docs.clear()


class TimestampedFakeRepository(FakeProductRepository):
    """The shared fake plus created_at/updated_at, so rows validate as ProductRead in API tests."""

    async def create(self, data):
        row = await super().create(data)
        now = datetime(2026, 11, 1, tzinfo=timezone.utc)
        row.created_at = row.updated_at = now
        return row


def make_row(product_id, name, brand, category, description, *, price="1000.00",
             availability="in_stock", features=(), specifications=None) -> SimpleNamespace:
    now = datetime(2026, 11, 1, tzinfo=timezone.utc)
    return SimpleNamespace(
        product_id=product_id, name=name, brand=brand, category=category, description=description,
        price=Decimal(price), availability=availability, features=list(features),
        specifications=specifications or {}, rating=None, rating_count=0,
        created_at=now, updated_at=now,
    )


def tiny_catalogue() -> list[SimpleNamespace]:
    """Distinct vocabularies per product, so expected rankings can be reasoned about by hand."""
    return [
        make_row("LAP-1", "Titan G1", "Forge", "laptop", "Gaming laptop with RTX graphics and fast refresh display",
                 price="90000.00", features=["RTX graphics", "RGB keyboard"]),
        make_row("LAP-2", "Campus Air", "Aerion", "laptop", "Lightweight student laptop with long battery for classes",
                 price="30000.00", features=["Lightweight design"]),
        make_row("LAP-3", "Dev Slim", "Aerion", "laptop", "Developer laptop for programming with 16GB memory",
                 price="55000.00", availability="out_of_stock", features=["Programming ready"]),
        make_row("PHN-1", "Pix Pro", "Pixelon", "smartphone", "Smartphone with excellent camera and bright amoled screen",
                 price="40000.00"),
        make_row("HDP-1", "Beat Buds", "BeatBud", "headphones", "Wireless earbuds with noise cancellation and deep bass",
                 price="2000.00", availability="discontinued"),
    ]


async def load_repo(rows: Sequence[SimpleNamespace]) -> TimestampedFakeRepository:
    repo = TimestampedFakeRepository()
    for r in rows:
        repo.rows[r.product_id] = r
    return repo

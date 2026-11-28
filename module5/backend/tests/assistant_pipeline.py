"""Builds the real Module 4 retrieval stack on fakes, plus the Module 5 services around it."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from app.services.assistant_service import AssistantService
from app.services.context_builder import ContextBuilder
from app.services.hybrid_retrieval_service import HybridRetrievalService
from app.services.intent_service import IntentService
from app.services.product_indexer import ProductIndexer
from app.services.product_service import ProductService
from app.services.rag_service import RAGService
from app.services.semantic_retrieval_service import SemanticRetrievalService
from tests.retrieval_fakes import HashingEmbedder, InMemoryVectorStore, load_repo, tiny_catalogue


class SpyRetriever:
    """Delegates to the real HybridRetrievalService and records how it was called."""

    def __init__(self, inner: HybridRetrievalService) -> None:
        self.inner = inner
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.error: BaseException | None = None

    async def search(self, query: str, **kwargs: Any):
        self.calls.append((query, kwargs))
        if self.error:
            raise self.error
        return await self.inner.search(query, **kwargs)


async def build_pipeline(llm, rows=None, **service_kwargs) -> SimpleNamespace:
    repo = await load_repo(rows if rows is not None else tiny_catalogue())
    embedder, store = HashingEmbedder(), InMemoryVectorStore()
    products = ProductService(repo)
    await ProductIndexer(products, embedder, store).index()
    hybrid = HybridRetrievalService(SemanticRetrievalService(embedder, store), products, default_top_k=5)
    spy = SpyRetriever(hybrid)
    service = AssistantService(
        IntentService(llm, products), spy, RAGService(llm), products,
        context_builder=ContextBuilder(), default_top_k=5, **service_kwargs,
    )
    return SimpleNamespace(service=service, repo=repo, store=store, embedder=embedder, products=products,
                           hybrid=hybrid, spy=spy)

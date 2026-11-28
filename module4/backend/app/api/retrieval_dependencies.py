"""Dependencies for the search endpoint (Module 4).

The embedder and the Chroma store are created lazily, once per application, and kept on
app.state. Creating them is cheap: the embedding model itself loads on first use. They are
`async def` on purpose, so they run on the event loop and two concurrent first requests cannot
both create them. Tests replace them by setting app.state.embedder / app.state.vector_store or
through app.dependency_overrides.
"""
from typing import Annotated

from fastapi import Depends, Request

from app.api.dependencies import ProductServiceDep
from app.core.dependencies import SettingsDep
from app.services.hybrid_retrieval_service import HybridRetrievalService
from app.services.semantic_retrieval_service import SemanticRetrievalService
from app.vectorstore.chroma_store import ChromaProductStore
from app.vectorstore.embedder import SentenceTransformerEmbedder
from app.vectorstore.types import Embedder, VectorStore


async def get_embedder(request: Request) -> Embedder:
    state = request.app.state
    if getattr(state, "embedder", None) is None:
        state.embedder = SentenceTransformerEmbedder.from_settings(state.settings)
    return state.embedder


EmbedderDep = Annotated[Embedder, Depends(get_embedder)]


async def get_vector_store(request: Request, embedder: EmbedderDep) -> VectorStore:
    state = request.app.state
    if getattr(state, "vector_store", None) is None:
        state.vector_store = ChromaProductStore.from_settings(
            state.settings, embedding_model=embedder.model_name
        )
    return state.vector_store


VectorStoreDep = Annotated[VectorStore, Depends(get_vector_store)]


async def get_semantic_service(
    embedder: EmbedderDep, store: VectorStoreDep, settings: SettingsDep
) -> SemanticRetrievalService:
    return SemanticRetrievalService(embedder, store, default_top_k=settings.retrieval_top_k)


SemanticServiceDep = Annotated[SemanticRetrievalService, Depends(get_semantic_service)]


async def get_hybrid_retrieval_service(
    semantic: SemanticServiceDep, products: ProductServiceDep, settings: SettingsDep
) -> HybridRetrievalService:
    return HybridRetrievalService(
        semantic,
        products,
        default_top_k=settings.retrieval_top_k,
        candidate_pool=settings.retrieval_candidate_pool,
    )


HybridServiceDep = Annotated[HybridRetrievalService, Depends(get_hybrid_retrieval_service)]

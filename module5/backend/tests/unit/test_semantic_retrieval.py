import pytest

from app.core.exceptions import BadRequestError
from app.services.product_indexer import ProductIndexer
from app.services.product_service import ProductService
from app.services.semantic_retrieval_service import MAX_QUERY_LENGTH, SemanticRetrievalService
from app.vectorstore.errors import EmbeddingError, InvalidTextError
from tests.retrieval_fakes import HashingEmbedder, InMemoryVectorStore, load_repo, tiny_catalogue


@pytest.fixture
async def semantic():
    repo = await load_repo(tiny_catalogue())
    emb, store = HashingEmbedder(), InMemoryVectorStore()
    await ProductIndexer(ProductService(repo), emb, store).index()
    return SemanticRetrievalService(emb, store, default_top_k=3)


async def test_relevant_product_ranks_first(semantic):
    assert (await semantic.search("gaming rtx graphics"))[0].product_id == "LAP-1"
    assert (await semantic.search("wireless earbuds noise cancellation"))[0].product_id == "HDP-1"


async def test_results_carry_only_id_score_and_rank(semantic):
    hit = (await semantic.search("gaming laptop"))[0]
    assert set(vars(hit)) == {"product_id", "similarity", "rank"}


async def test_ranks_are_sequential_and_scores_non_increasing(semantic):
    hits = await semantic.search("laptop", top_k=5)
    assert [h.rank for h in hits] == [1, 2, 3, 4, 5]
    assert [h.similarity for h in hits] == sorted((h.similarity for h in hits), reverse=True)


async def test_top_k_limits_results_and_defaults_apply(semantic):
    assert len(await semantic.search("laptop", top_k=2)) == 2
    assert len(await semantic.search("laptop")) == 3  # default_top_k


async def test_empty_collection_returns_no_hits():
    service = SemanticRetrievalService(HashingEmbedder(), InMemoryVectorStore())
    assert await service.search("laptop") == []


@pytest.mark.parametrize("bad", ["", "   ", None, 42, "x" * (MAX_QUERY_LENGTH + 1)])
async def test_invalid_queries_are_rejected(semantic, bad):
    with pytest.raises(InvalidTextError):
        await semantic.search(bad)


@pytest.mark.parametrize("bad", [0, -1, 1001, True, "5"])
async def test_invalid_top_k_is_a_bad_request(semantic, bad):
    with pytest.raises(BadRequestError):
        await semantic.search("laptop", top_k=bad)


async def test_embedding_failures_propagate_as_embedding_errors():
    class Broken(HashingEmbedder):
        def embed_query(self, text):
            raise EmbeddingError("down")

    with pytest.raises(EmbeddingError):
        await SemanticRetrievalService(Broken(), InMemoryVectorStore()).search("laptop")

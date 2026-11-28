"""POST /api/v1/search over HTTP with fakes (no database, no model, no ChromaDB)."""
import pytest

from app.api.retrieval_dependencies import get_hybrid_retrieval_service
from app.schemas.search import SearchRequest
from app.services.hybrid_retrieval_service import HybridRetrievalService
from app.services.product_indexer import ProductIndexer
from app.services.product_service import ProductService
from app.services.semantic_retrieval_service import SemanticRetrievalService
from app.vectorstore.errors import EmbeddingError
from tests.retrieval_fakes import HashingEmbedder, InMemoryVectorStore, load_repo, tiny_catalogue

URL = "/api/v1/search"


@pytest.fixture
async def api(app, client):
    repo = await load_repo(tiny_catalogue())
    emb, store = HashingEmbedder(), InMemoryVectorStore()
    products = ProductService(repo)
    await ProductIndexer(products, emb, store).index()
    service = HybridRetrievalService(SemanticRetrievalService(emb, store), products, default_top_k=3)
    app.dependency_overrides[get_hybrid_retrieval_service] = lambda: service
    yield client
    app.dependency_overrides.clear()


async def test_search_returns_products_scores_method_and_total(api):
    response = await api.post(URL, json={"query": "gaming rtx graphics laptop"})
    body = response.json()
    assert response.status_code == 200
    assert body["total"] == len(body["items"]) == 3 and body["top_k"] == 3
    assert body["retrieval_method"] == "semantic_chromadb+postgresql_filters"
    first = body["items"][0]
    assert first["product_id"] == "LAP-1" == first["product"]["product_id"]
    assert first["rank"] == 1 and first["retrieval_source"] == "chromadb"
    assert isinstance(first["relevance_score"], float)
    assert first["product"]["price"] == "90000.00"  # from the repository, not the index


async def test_filters_are_applied(api):
    body = (await api.post(URL, json={"query": "laptop", "category": "laptop", "max_price": 60000,
                                      "availability": "in_stock", "top_k": 10})).json()
    assert [i["product_id"] for i in body["items"]] == ["LAP-2"]


async def test_brand_filter_is_case_insensitive(api):
    body = (await api.post(URL, json={"query": "laptop", "brand": "AERION", "top_k": 10})).json()
    assert {i["product"]["brand"] for i in body["items"]} == {"Aerion"}


async def test_no_match_is_200_with_empty_items(api):
    response = await api.post(URL, json={"query": "laptop", "max_price": 100})
    assert response.status_code == 200 and response.json()["items"] == [] and response.json()["total"] == 0


@pytest.mark.parametrize("payload", [
    {}, {"query": ""}, {"query": "   "}, {"query": "x" * 501}, {"query": "a", "top_k": 0},
    {"query": "a", "top_k": 101}, {"query": "a", "min_price": 10, "max_price": 5},
    {"query": "a", "min_price": -1}, {"query": "a", "availability": "maybe"}, {"query": "a", "bogus": 1},
])
async def test_invalid_requests_are_422(api, payload):
    response = await api.post(URL, json=payload)
    assert response.status_code == 422 and response.json()["error"]["code"] == "validation_error"


async def test_embedding_outage_is_a_503_in_the_standard_error_shape(app, client):
    class Down(HashingEmbedder):
        def embed_query(self, text):
            raise EmbeddingError()

    repo = await load_repo(tiny_catalogue())
    service = HybridRetrievalService(
        SemanticRetrievalService(Down(), InMemoryVectorStore()), ProductService(repo))
    app.dependency_overrides[get_hybrid_retrieval_service] = lambda: service
    response = await client.post(URL, json={"query": "laptop"})
    assert response.status_code == 503 and response.json()["error"]["code"] == "embedding_unavailable"


async def test_empty_index_returns_a_warning(app, client):
    repo = await load_repo(tiny_catalogue())
    service = HybridRetrievalService(
        SemanticRetrievalService(HashingEmbedder(), InMemoryVectorStore()), ProductService(repo))
    app.dependency_overrides[get_hybrid_retrieval_service] = lambda: service
    body = (await client.post(URL, json={"query": "laptop"})).json()
    assert body["items"] == [] and "index" in body["warnings"][0].lower()


def test_request_schema_strips_and_normalizes():
    req = SearchRequest(query="  laptop  ", category=" Laptop ", brand=" Aerion ")
    assert (req.query, req.category, req.brand) == ("laptop", "laptop", "Aerion")

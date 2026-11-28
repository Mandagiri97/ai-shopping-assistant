"""Module 4 integration: real PostgreSQL (dedicated TEST_DATABASE_URL, rollback-only session) +
real embedded ChromaDB + deterministic fake embedder (no model download).

Nothing here touches a production database: the `session` fixture wraps everything in a
transaction that is always rolled back, and Chroma collections are unique per test and in memory.
"""
import uuid
from decimal import Decimal

import chromadb
import pytest

from app.api.dependencies import get_db_session
from app.catalogue import build_catalogue_records
from app.schemas.product import ProductUpdate
from app.services.hybrid_retrieval_service import HybridRetrievalService
from app.services.product_indexer import ProductIndexer
from app.services.product_service import ProductService
from app.services.semantic_retrieval_service import SemanticRetrievalService
from app.vectorstore.chroma_store import ChromaProductStore
from tests.retrieval_fakes import HashingEmbedder

RECORDS = build_catalogue_records()
BY_ID = {r["product_id"]: r for r in RECORDS}


@pytest.fixture
def parts(repo, seeded):
    client = chromadb.EphemeralClient()
    name = f"test_{uuid.uuid4().hex}"
    emb = HashingEmbedder()
    store = ChromaProductStore(client, name, embedding_model=emb.model_name)
    products = ProductService(repo)
    yield products, emb, store
    try:
        client.delete_collection(name)
    except Exception:  # noqa: BLE001
        pass


@pytest.fixture
async def indexed(parts):
    products, emb, store = parts
    indexer = ProductIndexer(products, emb, store, batch_size=40)
    report = await indexer.index()
    service = HybridRetrievalService(
        SemanticRetrievalService(emb, store), products, default_top_k=10, candidate_pool=30)
    return service, indexer, store, report


async def test_all_150_products_are_indexed_from_postgres(indexed):
    _, indexer, store, report = indexed
    assert (report.total_products, report.embedded, report.ok) == (150, 150, True)
    assert store.count() == 150 and (await indexer.verify()).ok


async def test_repeated_indexing_is_safe(indexed):
    _, indexer, store, _ = indexed
    again = await indexer.index()
    assert (again.embedded, again.unchanged) == (0, 150) and store.count() == 150
    forced = await indexer.index(force=True)
    assert forced.embedded == 150 and store.count() == 150


async def test_search_returns_postgres_facts_without_duplicates(indexed):
    service, *_ = indexed
    result = await service.search("lightweight laptop for programming", top_k=10)
    found = [h.product.product_id for h in result.items]
    assert len(found) == len(set(found)) == 10
    for hit in result.items:
        record = BY_ID[hit.product.product_id]
        assert hit.product.price == Decimal(record["price"]) and hit.product.name == record["name"]


async def test_price_category_brand_and_availability_filters(indexed):
    service, *_ = indexed
    cheap = await service.search("laptop", category="laptop", max_price=Decimal("60000"), top_k=100)
    assert cheap.total > 0
    assert all(h.product.category == "laptop" and h.product.price <= 60000 for h in cheap.items)
    expected = {r["product_id"] for r in RECORDS if r["category"] == "laptop" and Decimal(r["price"]) <= 60000}
    assert {h.product.product_id for h in cheap.items} == expected  # exact, not approximate

    boundary = await service.search("laptop", category="laptop", min_price=Decimal("60000"),
                                    max_price=Decimal("60000"), top_k=100)
    assert {h.product.price for h in boundary.items} == {Decimal("60000.00")}  # inclusive bounds

    in_stock = await service.search("phone", availability="in_stock", top_k=100)
    assert in_stock.total > 0 and all(h.product.availability == "in_stock" for h in in_stock.items)
    out = await service.search("phone", availability="out_of_stock", top_k=100)
    assert {h.product.product_id for h in out.items} == {
        r["product_id"] for r in RECORDS if r["availability"] == "out_of_stock"}

    brand = BY_ID["LAP-0001"]["brand"]
    by_brand = await service.search("laptop", brand=brand.upper(), top_k=100)
    assert by_brand.total > 0 and {h.product.brand for h in by_brand.items} == {brand}


async def test_changes_in_postgres_win_over_the_stale_index(indexed, repo):
    service, *_ = indexed
    await repo.update("LAP-0001", ProductUpdate(price=Decimal("1.00")))
    cheap = await service.search("laptop", category="laptop", max_price=Decimal("2"), top_k=10)
    assert [h.product.product_id for h in cheap.items] == ["LAP-0001"]
    assert cheap.items[0].product.price == Decimal("1.00")  # the index never knew this price


async def test_deleted_products_disappear_from_results_and_are_reported_stale(indexed, repo):
    service, indexer, *_ = indexed
    await repo.delete("PHN-0001")
    result = await service.search("smartphone", category="smartphone", top_k=100)
    assert "PHN-0001" not in {h.product.product_id for h in result.items}
    assert (await indexer.verify()).stale == ["PHN-0001"]
    cleaned = await indexer.index()
    assert cleaned.deleted_stale == 1 and (await indexer.verify()).ok


async def test_search_api_end_to_end(app, client, session, parts, indexed):
    service, *_ = indexed

    async def _session():
        yield session

    from app.api.retrieval_dependencies import get_hybrid_retrieval_service

    app.dependency_overrides[get_db_session] = _session
    app.dependency_overrides[get_hybrid_retrieval_service] = lambda: service
    try:
        response = await client.post("/api/v1/search", json={
            "query": "lightweight laptop for programming", "category": "laptop",
            "min_price": 40000, "max_price": 100000, "availability": "in_stock", "top_k": 5})
        listing = await client.get("/api/v1/products", params={"limit": 1})
    finally:
        app.dependency_overrides.clear()
    body = response.json()
    assert response.status_code == 200 and 0 < body["total"] <= 5
    assert all(40000 <= float(i["product"]["price"]) <= 100000 for i in body["items"])
    assert listing.status_code == 200 and listing.json()["total"] == 150  # Module 3 endpoint unaffected

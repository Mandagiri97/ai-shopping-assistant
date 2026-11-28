"""HybridRetrievalService: semantic candidates + exact PostgreSQL-style filtering (fake repository)."""
from decimal import Decimal

import pytest

from app.catalogue import build_catalogue_records
from app.core.exceptions import BadRequestError
from app.services.catalogue_seeder import CatalogueSeeder, to_product_create
from app.services.hybrid_retrieval_service import EMPTY_INDEX_WARNING, HybridRetrievalService
from app.services.product_indexer import ProductIndexer
from app.services.product_service import ProductService
from app.services.semantic_retrieval_service import SemanticRetrievalService
from app.vectorstore.errors import InvalidTextError
from app.vectorstore.types import VectorHit
from tests.retrieval_fakes import (
    HashingEmbedder,
    InMemoryVectorStore,
    TimestampedFakeRepository,
    load_repo,
    tiny_catalogue,
)


async def build(repo, *, pool=100, top_k=10):
    emb, store = HashingEmbedder(), InMemoryVectorStore()
    products = ProductService(repo)
    await ProductIndexer(products, emb, store).index()
    semantic = SemanticRetrievalService(emb, store)
    return HybridRetrievalService(semantic, products, default_top_k=top_k, candidate_pool=pool), repo, store


@pytest.fixture
async def tiny():
    return await build(await load_repo(tiny_catalogue()))


@pytest.fixture
async def full():
    repo = TimestampedFakeRepository()
    await CatalogueSeeder(repo).seed([to_product_create(r) for r in build_catalogue_records()])
    return await build(repo, pool=20, top_k=5)


def ids(result):
    return [h.product.product_id for h in result.items]


async def test_semantic_order_is_preserved_after_filtering(tiny):
    service, _, _ = tiny
    result = await service.search("developer laptop for programming", category="laptop")
    assert ids(result)[0] == "LAP-3"
    assert [h.rank for h in result.items] == [1, 2, 3]
    scores = [h.similarity for h in result.items]
    assert scores == sorted(scores, reverse=True)


async def test_category_brand_price_and_availability_filters(tiny):
    service, _, _ = tiny
    assert set(ids(await service.search("laptop", category="laptop"))) == {"LAP-1", "LAP-2", "LAP-3"}
    assert set(ids(await service.search("laptop", brand="aerion"))) == {"LAP-2", "LAP-3"}  # case-insensitive
    assert set(ids(await service.search("laptop", max_price=Decimal("55000"), min_price=Decimal("30000")))) == {
        "LAP-2", "LAP-3", "PHN-1"}  # bounds are inclusive
    assert set(ids(await service.search("laptop", availability="in_stock"))) == {"LAP-1", "LAP-2", "PHN-1"}
    assert ids(await service.search("laptop", availability="discontinued")) == ["HDP-1"]


async def test_no_match_returns_an_empty_result_not_an_error(tiny):
    service, _, _ = tiny
    result = await service.search("laptop", category="laptop", max_price=Decimal("10000"))
    assert result.items == [] and result.total == 0 and result.warnings == []
    assert (await service.search("laptop", brand="NoSuchBrand")).items == []


async def test_prices_and_availability_come_from_postgres_not_the_index(tiny):
    service, repo, _ = tiny
    repo.rows["LAP-2"].price = Decimal("99999.00")  # changed after indexing; index is now stale
    repo.rows["LAP-1"].availability = "out_of_stock"
    cheap = await service.search("laptop", category="laptop", max_price=Decimal("60000"))
    assert "LAP-2" not in ids(cheap)
    in_stock = await service.search("laptop", category="laptop", availability="in_stock")
    assert "LAP-1" not in ids(in_stock)
    returned = {h.product.product_id: h.product.price for h in (await service.search("laptop")).items}
    assert returned["LAP-2"] == Decimal("99999.00")


async def test_deleted_products_are_skipped(tiny):
    service, repo, _ = tiny
    del repo.rows["LAP-1"]  # still in the index
    result = await service.search("gaming rtx graphics laptop")
    assert "LAP-1" not in ids(result) and result.total == len(result.items) > 0


async def test_duplicate_candidates_are_returned_once(tiny):
    service, _, store = tiny
    original = store.query
    store.query = lambda vec, n: [VectorHit(h.product_id, h.similarity) for h in original(vec, n) for _ in (0, 1)]
    result = await service.search("laptop")
    assert len(ids(result)) == len(set(ids(result)))


async def test_empty_index_gives_a_warning_not_a_crash():
    repo = await load_repo(tiny_catalogue())
    emb = HashingEmbedder()
    service = HybridRetrievalService(SemanticRetrievalService(emb, InMemoryVectorStore()), ProductService(repo))
    result = await service.search("laptop")
    assert result.items == [] and result.warnings == [EMPTY_INDEX_WARNING]


async def test_candidate_pool_widens_until_enough_matches_are_found(full):
    service, _, store = full
    # The top semantic candidates for this query are laptops, but the filter wants smartwatches.
    result = await service.search("developer laptop programming", category="smartwatch", top_k=5)
    assert result.total == 5 and {h.product.category for h in result.items} == {"smartwatch"}
    assert result.candidates_considered > 25  # the pool grew beyond the initial 25


async def test_filters_are_respected_on_the_full_catalogue(full):
    service, _, _ = full
    result = await service.search(
        "lightweight laptop for programming", category="laptop", min_price=Decimal("40000"),
        max_price=Decimal("100000"), availability="in_stock", top_k=10)
    assert result.total > 0
    for h in result.items:
        p = h.product
        assert p.category == "laptop" and p.availability == "in_stock"
        assert Decimal("40000") <= p.price <= Decimal("100000")
    assert len(ids(result)) == len(set(ids(result)))


async def test_top_k_limits_results(full):
    service, _, _ = full
    assert (await service.search("phone", top_k=3)).total == 3
    assert (await service.search("phone")).total == 5  # default_top_k fixture value


@pytest.mark.parametrize("kwargs", [{"top_k": 0}, {"top_k": 101}, {"top_k": True},
                                    {"min_price": Decimal(10), "max_price": Decimal(1)},
                                    {"min_price": Decimal(-1)}])
async def test_invalid_arguments_are_bad_requests(tiny, kwargs):
    service, _, _ = tiny
    with pytest.raises(BadRequestError):
        await service.search("laptop", **kwargs)


@pytest.mark.parametrize("bad", ["", "   "])
async def test_blank_query_is_rejected(tiny, bad):
    service, _, _ = tiny
    with pytest.raises(InvalidTextError):
        await service.search(bad)

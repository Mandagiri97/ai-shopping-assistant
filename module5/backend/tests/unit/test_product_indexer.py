"""ProductIndexer with in-memory fakes (no database, no model, no ChromaDB)."""
from types import SimpleNamespace

import pytest

from app.catalogue import build_catalogue_records
from app.services.catalogue_seeder import CatalogueSeeder, to_product_create
from app.services.product_indexer import ProductIndexer
from app.services.product_service import ProductService
from tests.fakes import FakeProductRepository
from tests.retrieval_fakes import HashingEmbedder, InMemoryVectorStore


@pytest.fixture
async def repo():
    repo = FakeProductRepository()
    await CatalogueSeeder(repo).seed([to_product_create(r) for r in build_catalogue_records()])
    return repo


def make(repo, embedder=None, store=None, **kw):
    embedder, store = embedder or HashingEmbedder(), store or InMemoryVectorStore()
    return ProductIndexer(ProductService(repo), embedder, store, **kw), embedder, store


async def test_full_index_embeds_every_product_in_batches(repo):
    indexer, emb, store = make(repo, batch_size=40, page_size=60)  # also exercises paging
    report = await indexer.index()
    assert (report.total_products, report.embedded, report.unchanged, report.ok) == (150, 150, 0, True)
    assert store.count() == 150
    assert emb.document_calls == [40, 40, 40, 30]


async def test_repeated_indexing_is_idempotent(repo):
    indexer, emb, store = make(repo)
    await indexer.index()
    calls_before = len(emb.document_calls)
    second = await indexer.index()
    assert (second.embedded, second.unchanged) == (0, 150)
    assert len(emb.document_calls) == calls_before  # nothing was embedded again
    assert store.count() == 150


async def test_force_reembeds_everything_without_duplicates(repo):
    indexer, _, store = make(repo)
    await indexer.index()
    report = await indexer.index(force=True)
    assert report.embedded == 150 and store.count() == 150


async def test_only_changed_products_are_reembedded(repo):
    indexer, _, store = make(repo)
    await indexer.index()
    repo.rows["LAP-0001"].description += " Now with a fingerprint reader."
    report = await indexer.index()
    assert report.embedded == 1 and report.unchanged == 149


async def test_price_changes_do_not_trigger_reindexing(repo):
    indexer, _, _ = make(repo)
    await indexer.index()
    repo.rows["LAP-0001"].price = repo.rows["LAP-0001"].price + 1
    repo.rows["LAP-0001"].availability = "out_of_stock"
    assert (await indexer.index()).embedded == 0  # volatile facts are not in the index


async def test_stale_entries_are_removed_when_a_product_is_deleted(repo):
    indexer, _, store = make(repo)
    await indexer.index()
    del repo.rows["PHN-0001"]
    report = await indexer.index()
    assert report.deleted_stale == 1 and store.count() == 149 and "PHN-0001" not in store.docs


async def test_dry_run_changes_nothing(repo):
    indexer, emb, store = make(repo)
    report = await indexer.index(dry_run=True)
    assert report.dry_run and report.embedded == 150
    assert store.count() == 0 and emb.document_calls == []


async def test_indexing_never_modifies_postgres_records(repo):
    before = {pid: vars(row).copy() for pid, row in repo.rows.items()}
    writes_before = list(repo.writes)
    indexer, _, _ = make(repo)
    await indexer.index()
    assert {pid: vars(row) for pid, row in repo.rows.items()} == before
    assert repo.writes == writes_before


async def test_a_failing_batch_is_reported_not_hidden(repo):
    emb = HashingEmbedder()
    emb.fail_on_call = 2
    indexer, _, store = make(repo, embedder=emb, batch_size=50)
    report = await indexer.index()
    assert not report.ok and len(report.failed) == 50
    assert report.embedded == 100 and store.count() == 100  # other batches still landed
    retry = await indexer.index()  # a rerun finishes the job
    assert retry.ok and retry.embedded == 50 and store.count() == 150


async def test_verify_detects_missing_outdated_and_stale(repo):
    indexer, _, store = make(repo)
    assert not (await indexer.verify()).ok  # nothing indexed yet
    await indexer.index()
    assert (await indexer.verify()).ok
    repo.rows["LAP-0002"].description += " changed"
    del repo.rows["PHN-0002"]
    store.docs.pop("LAP-0003")
    report = await indexer.verify()
    assert report.outdated == ["LAP-0002"] and report.stale == ["PHN-0002"] and report.missing == ["LAP-0003"]


def test_invalid_sizes_are_rejected():
    with pytest.raises(ValueError):
        ProductIndexer(SimpleNamespace(), HashingEmbedder(), InMemoryVectorStore(), batch_size=0)

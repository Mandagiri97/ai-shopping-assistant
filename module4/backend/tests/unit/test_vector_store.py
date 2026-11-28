"""The vector-store contract, run against the in-memory fake AND real ChromaDB (embedded, no
server, no model download: vectors come from a deterministic hashing embedder).
"""
import uuid

import chromadb
import pytest

from app.vectorstore.chroma_store import ChromaProductStore
from app.vectorstore.errors import VectorStoreError
from app.vectorstore.types import IndexedDocument
from tests.retrieval_fakes import HashingEmbedder, InMemoryVectorStore

EMB = HashingEmbedder()


def doc(pid, text, category="laptop", brand="Aerion", h="h1"):
    return IndexedDocument(pid, text, EMB.embed_query(text), category, brand, h)


@pytest.fixture(params=["memory", "chroma"])
def store(request):
    if request.param == "memory":
        yield InMemoryVectorStore()
        return
    client = chromadb.EphemeralClient()
    name = f"test_{uuid.uuid4().hex}"
    yield ChromaProductStore(client, name, embedding_model=EMB.model_name)
    try:
        client.delete_collection(name)
    except Exception:  # noqa: BLE001
        pass


def test_empty_store_counts_zero_and_queries_empty(store):
    assert store.count() == 0
    assert store.query(EMB.embed_query("laptop"), 5) == []
    assert store.get_hashes() == {}


def test_upsert_then_query_returns_nearest_first(store):
    store.upsert([doc("A", "gaming laptop rtx"), doc("B", "student laptop battery"), doc("C", "phone camera")])
    hits = store.query(EMB.embed_query("gaming laptop rtx"), 3)
    assert [h.product_id for h in hits][0] == "A"
    assert hits[0].similarity == pytest.approx(1.0, abs=1e-3)
    assert [h.similarity for h in hits] == sorted((h.similarity for h in hits), reverse=True)


def test_requesting_more_results_than_entries_is_clamped(store):
    store.upsert([doc("A", "one"), doc("B", "two")])
    assert len(store.query(EMB.embed_query("one"), 50)) == 2


def test_upserting_the_same_ids_twice_creates_no_duplicates(store):
    store.upsert([doc("A", "gaming laptop"), doc("B", "phone")])
    store.upsert([doc("A", "gaming laptop"), doc("B", "phone")])
    assert store.count() == 2


def test_upsert_replaces_the_existing_entry(store):
    store.upsert([doc("A", "gaming laptop", h="old")])
    store.upsert([doc("A", "tablet", h="new")])
    assert store.count() == 1 and store.get_hashes() == {"A": "new"}


def test_get_hashes_lists_every_entry(store):
    store.upsert([doc("A", "x one", h="1"), doc("B", "y two", h="2")])
    assert store.get_hashes() == {"A": "1", "B": "2"}


def test_delete_removes_entries_and_ignores_unknown_ids(store):
    store.upsert([doc("A", "x one"), doc("B", "y two")])
    store.delete(["A", "does-not-exist"])
    assert set(store.get_hashes()) == {"B"}
    store.delete([])  # no-op


def test_reset_empties_the_store(store):
    store.upsert([doc("A", "x one")])
    store.reset()
    assert store.count() == 0
    store.upsert([doc("B", "y two")])
    assert set(store.get_hashes()) == {"B"}


def test_non_positive_n_results_returns_nothing(store):
    store.upsert([doc("A", "x one")])
    assert store.query(EMB.embed_query("x"), 0) == []


# ---------------------------------------------------------------- ChromaDB specifics
@pytest.fixture
def chroma_pair():
    client = chromadb.EphemeralClient()
    name = f"test_{uuid.uuid4().hex}"
    yield client, name
    try:
        client.delete_collection(name)
    except Exception:  # noqa: BLE001
        pass


def test_collection_is_created_with_cosine_space_and_model_name(chroma_pair):
    client, name = chroma_pair
    ChromaProductStore(client, name, embedding_model="m1").count()
    meta = client.get_collection(name).metadata
    assert meta["hnsw:space"] == "cosine" and meta["embedding_model"] == "m1"


def test_only_descriptive_metadata_is_stored_never_price_or_stock(chroma_pair):
    client, name = chroma_pair
    s = ChromaProductStore(client, name, embedding_model=EMB.model_name)
    s.upsert([doc("A", "gaming laptop", category="laptop", brand="Forge", h="abc")])
    got = client.get_collection(name).get(ids=["A"], include=["metadatas", "documents"])
    assert got["metadatas"][0] == {"category": "laptop", "brand": "Forge", "content_hash": "abc"}
    assert got["documents"][0] == "gaming laptop"


def test_opening_a_collection_built_with_another_model_is_refused(chroma_pair):
    client, name = chroma_pair
    ChromaProductStore(client, name, embedding_model="model-a").count()
    with pytest.raises(VectorStoreError, match="--rebuild"):
        ChromaProductStore(client, name, embedding_model="model-b").count()


def test_vectors_persist_across_store_instances(tmp_path):
    first = chromadb.PersistentClient(path=str(tmp_path / "chroma"))
    ChromaProductStore(first, "products", embedding_model=EMB.model_name).upsert([doc("A", "gaming laptop")])
    second = ChromaProductStore(first, "products", embedding_model=EMB.model_name)  # a fresh wrapper
    assert second.count() == 1


def test_chroma_failures_become_vector_store_errors():
    class BrokenClient:
        def get_collection(self, **kw):
            raise RuntimeError("disk on fire")

        create_collection = get_collection

    with pytest.raises(VectorStoreError):
        ChromaProductStore(BrokenClient(), "products", embedding_model="m").count()


def test_mixed_embedding_sizes_in_one_batch_are_rejected():
    a = IndexedDocument("A", "t", [1.0, 0.0], "c", "b", "h")
    b = IndexedDocument("B", "t", [1.0, 0.0, 0.0], "c", "b", "h")
    with pytest.raises(VectorStoreError):
        ChromaProductStore(object(), "products", embedding_model="m").upsert([a, b])

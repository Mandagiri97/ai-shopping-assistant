import pytest
from pydantic import ValidationError

from app.core.config import Settings


def s(**kw):
    return Settings(_env_file=None, **kw)


def test_defaults_are_sensible_for_local_development():
    cfg = s()
    assert cfg.embedding_model == "sentence-transformers/all-MiniLM-L6-v2"
    assert (cfg.embedding_batch_size, cfg.retrieval_top_k, cfg.retrieval_candidate_pool) == (32, 10, 100)
    assert cfg.chroma_persist_directory == "./data/chroma" and cfg.chroma_collection_name == "products"


def test_values_can_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
    monkeypatch.setenv("CHROMA_PERSIST_DIRECTORY", "/tmp/chroma-x")
    monkeypatch.setenv("RETRIEVAL_TOP_K", "7")
    cfg = s()
    assert (cfg.embedding_model, cfg.chroma_persist_directory, cfg.retrieval_top_k) == (
        "BAAI/bge-small-en-v1.5", "/tmp/chroma-x", 7)


@pytest.mark.parametrize("kw", [
    {"embedding_batch_size": 0}, {"embedding_batch_size": 1000}, {"retrieval_top_k": 0},
    {"retrieval_top_k": 101}, {"retrieval_candidate_pool": 0}, {"embedding_model": ""},
    {"chroma_persist_directory": ""}, {"chroma_collection_name": "a"}, {"chroma_collection_name": "bad name!"},
])
def test_invalid_values_are_rejected(kw):
    with pytest.raises(ValidationError):
        s(**kw)

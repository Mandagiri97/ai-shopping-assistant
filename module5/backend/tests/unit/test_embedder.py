"""SentenceTransformerEmbedder with a fake model: no download, no GPU, no network."""
import math

import pytest

from app.vectorstore.embedder import SentenceTransformerEmbedder
from app.vectorstore.errors import EmbeddingError, InvalidTextError


class FakeModel:
    def __init__(self, make=lambda texts: [[3.0, 4.0] for _ in texts]):
        self.make, self.calls = make, []

    def encode(self, texts, **kwargs):
        self.calls.append((list(texts), kwargs))
        return self.make(texts)


def embedder(model=None, **kw):
    model = model or FakeModel()
    loads = []

    def loader():
        loads.append(1)
        return model

    e = SentenceTransformerEmbedder("fake/model", model_loader=loader, **kw)
    e.loads = loads
    return e


def test_vectors_are_normalized_and_dimension_is_reported():
    e = embedder()
    vectors = e.embed_documents(["a laptop", "a phone"])
    assert vectors == [[0.6, 0.8], [0.6, 0.8]]
    assert all(math.isclose(sum(x * x for x in v), 1.0) for v in vectors)
    assert e.dimension == 2


def test_model_is_loaded_once_across_calls():
    e = embedder()
    e.embed_documents(["a"])
    e.embed_query("b")
    _ = e.dimension
    assert len(e.loads) == 1


def test_query_embedding_uses_the_same_model_and_is_stripped():
    model = FakeModel()
    e = embedder(model)
    e.embed_query("  hello  ")
    assert model.calls[-1][0] == ["hello"]


def test_batch_size_and_normalization_are_requested_from_the_model():
    model = FakeModel()
    embedder(model, batch_size=7).embed_documents(["a"])
    kwargs = model.calls[-1][1]
    assert kwargs["batch_size"] == 7 and kwargs["normalize_embeddings"] is True


@pytest.mark.parametrize("bad", ["just a string", [""], ["   "], [1], ["ok", None], None])
def test_invalid_document_inputs_are_rejected(bad):
    with pytest.raises(InvalidTextError):
        embedder().embed_documents(bad)


@pytest.mark.parametrize("bad", ["", "   ", None, 5])
def test_invalid_queries_are_rejected(bad):
    with pytest.raises(InvalidTextError):
        embedder().embed_query(bad)


def test_empty_list_returns_empty_list_without_loading_the_model():
    e = embedder()
    assert e.embed_documents([]) == []
    assert e.loads == []


def test_model_load_failure_becomes_embedding_error_and_is_retried_later():
    attempts = []

    def loader():
        attempts.append(1)
        if len(attempts) == 1:
            raise OSError("no network")
        return FakeModel()

    e = SentenceTransformerEmbedder("fake/model", model_loader=loader)
    with pytest.raises(EmbeddingError):
        e.embed_query("x")
    assert e.embed_query("x") == [0.6, 0.8]  # the second attempt succeeds


def test_encode_failure_becomes_embedding_error():
    class Broken(FakeModel):
        def encode(self, texts, **kw):
            if len(self.calls) >= 1:
                raise RuntimeError("boom")
            self.calls.append(texts)
            return [[1.0, 0.0] for _ in texts]  # the dimension probe succeeds

    with pytest.raises(EmbeddingError):
        embedder(Broken()).embed_documents(["a"])


@pytest.mark.parametrize(
    "make",
    [
        lambda t: [[float("nan"), 1.0] for _ in t],
        lambda t: [[0.0, 0.0] for _ in t],
        lambda t: [[1.0, 0.0]],  # wrong number of vectors for 2 inputs
    ],
)
def test_unusable_model_output_is_an_embedding_error(make):
    with pytest.raises(EmbeddingError):
        embedder(FakeModel(make)).embed_documents(["a", "b"])


def test_constructor_validates_arguments():
    with pytest.raises(ValueError):
        SentenceTransformerEmbedder("  ")
    with pytest.raises(ValueError):
        SentenceTransformerEmbedder("m", batch_size=0)

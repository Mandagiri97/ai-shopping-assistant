"""Sentence Transformers embedding service.

The model is loaded once (lazily, on first use, thread-safe) and reused by every request.
Encoding is CPU-bound and synchronous; async callers run it with asyncio.to_thread so the event
loop is never blocked. Output vectors are always unit length, so cosine similarity is a dot product.
"""
from __future__ import annotations

import logging
import math
import threading
from collections.abc import Callable, Sequence
from typing import Any

from app.vectorstore.errors import EmbeddingError, InvalidTextError

logger = logging.getLogger(__name__)

_UNIT_TOLERANCE = 1e-3


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    if not math.isfinite(norm) or norm == 0.0:
        raise EmbeddingError("The embedding model returned an unusable vector.")
    if abs(norm - 1.0) <= _UNIT_TOLERANCE:
        return vector
    return [x / norm for x in vector]


class SentenceTransformerEmbedder:
    def __init__(
        self,
        model_name: str,
        *,
        batch_size: int = 32,
        model_loader: Callable[[], Any] | None = None,
    ) -> None:
        if not isinstance(model_name, str) or not model_name.strip():
            raise ValueError("model_name must be a non-empty string")
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        self.model_name = model_name.strip()
        self._batch_size = batch_size
        self._loader = model_loader or self._load_sentence_transformer
        self._model: Any | None = None
        self._dimension: int | None = None
        self._lock = threading.Lock()

    @classmethod
    def from_settings(cls, settings: Any, *, batch_size: int | None = None) -> "SentenceTransformerEmbedder":
        """Cheap: does NOT load the model (that happens on first use)."""
        return cls(settings.embedding_model, batch_size=batch_size or settings.embedding_batch_size)

    # ------------------------------------------------------------------ model lifecycle
    def _load_sentence_transformer(self) -> Any:
        from sentence_transformers import SentenceTransformer  # heavy import, kept lazy

        return SentenceTransformer(self.model_name)

    def _ensure_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is None:  # another thread may have loaded it while we waited
                try:
                    logger.info("embedding_model_loading", extra={"embedding_model": self.model_name})
                    model = self._loader()
                    probe = self._encode_with(model, ["dimension probe"])
                except EmbeddingError:
                    raise
                except Exception as exc:  # noqa: BLE001 - any loader failure becomes one clean error
                    logger.error(
                        "embedding_model_load_failed",
                        extra={"embedding_model": self.model_name, "error_type": type(exc).__name__},
                    )
                    raise EmbeddingError(
                        "The embedding model could not be loaded. Check EMBEDDING_MODEL, and that "
                        "the model can be downloaded on first use (internet access) or is cached."
                    ) from exc
                self._dimension = len(probe[0])
                self._model = model
                logger.info(
                    "embedding_model_loaded",
                    extra={"embedding_model": self.model_name, "dimension": self._dimension},
                )
        return self._model

    @property
    def dimension(self) -> int:
        self._ensure_model()
        assert self._dimension is not None
        return self._dimension

    # ------------------------------------------------------------------ encoding
    def _encode_with(self, model: Any, texts: list[str]) -> list[list[float]]:
        raw = model.encode(
            texts,
            batch_size=self._batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        vectors = [[float(x) for x in row] for row in raw]
        if len(vectors) != len(texts):
            raise EmbeddingError("The embedding model returned the wrong number of vectors.")
        if not vectors:
            return vectors
        width = len(vectors[0])
        if width == 0 or any(len(v) != width for v in vectors):
            raise EmbeddingError("The embedding model returned vectors of inconsistent size.")
        if self._dimension is not None and width != self._dimension:
            raise EmbeddingError("The embedding model returned vectors of an unexpected size.")
        if any(not math.isfinite(x) for v in vectors for x in v):
            raise EmbeddingError("The embedding model returned non-finite values.")
        return [_normalize(v) for v in vectors]

    @staticmethod
    def _clean(texts: Sequence[str]) -> list[str]:
        if isinstance(texts, (str, bytes)) or not isinstance(texts, Sequence):
            raise InvalidTextError("Texts to embed must be given as a list of strings.")
        cleaned: list[str] = []
        for index, text in enumerate(texts):
            if not isinstance(text, str) or not text.strip():
                raise InvalidTextError(f"Text at position {index} is empty or not a string.")
            cleaned.append(text.strip())
        return cleaned

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        cleaned = self._clean(texts)
        if not cleaned:
            return []
        model = self._ensure_model()
        try:
            return self._encode_with(model, cleaned)
        except EmbeddingError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.error("embedding_failed", extra={"error_type": type(exc).__name__})
            raise EmbeddingError("Embedding generation failed.") from exc

    def embed_query(self, text: str) -> list[float]:
        if not isinstance(text, str) or not text.strip():
            raise InvalidTextError("The query text is empty or not a string.")
        return self.embed_documents([text])[0]

"""Errors for embedding and vector storage. They extend the existing AppError family, so the
centralized handlers already turn them into the standard JSON error shape (no new handlers)."""
from app.core.exceptions import BadRequestError, ServiceUnavailableError


class InvalidTextError(BadRequestError):
    """The text to embed (a query or a document) is empty, blank or not a string."""

    code = "invalid_text"
    default_message = "The text to embed must be a non-empty string."


class EmbeddingError(ServiceUnavailableError):
    """The embedding model could not be loaded or failed while encoding."""

    code = "embedding_unavailable"
    default_message = "The embedding model is temporarily unavailable."


class VectorStoreError(ServiceUnavailableError):
    """ChromaDB could not be opened or an operation on it failed."""

    code = "vector_store_unavailable"
    default_message = "The vector index is temporarily unavailable."

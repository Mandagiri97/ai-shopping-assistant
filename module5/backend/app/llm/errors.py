"""Errors of the AI layer (Module 5). They extend AppError, so the existing centralized handlers
already render them in the standard JSON error shape. Client-facing messages are deliberately
generic: they never name the provider's response, a key, a model or an internal setting.
`category` is for logs and metrics only."""
from app.core.exceptions import AppError, ServiceUnavailableError


class AssistantNotConfiguredError(ServiceUnavailableError):
    code = "assistant_not_configured"
    category = "not_configured"
    default_message = "The AI assistant is not configured on this server."


class LLMError(AppError):
    """Base for failures of the language-model provider."""

    status_code = 502
    code = "assistant_upstream_error"
    category = "upstream_error"
    default_message = "The AI service could not complete the request."


class LLMAuthenticationError(LLMError):
    # Not retryable. The client only learns "server problem"; the log says "authentication".
    category = "authentication"
    default_message = "The AI service is not available because of a server configuration problem."


class LLMRequestError(LLMError):
    """The provider rejected the request itself (400/404/422): retrying cannot help."""

    category = "invalid_request"


class LLMRateLimitError(LLMError):
    status_code = 429
    code = "assistant_rate_limited"
    category = "rate_limit"
    default_message = "The AI service is busy right now. Please try again shortly."


class LLMTimeoutError(LLMError):
    status_code = 504
    code = "assistant_timeout"
    category = "timeout"
    default_message = "The AI service took too long to answer. Please try again."


class LLMUnavailableError(LLMError):
    status_code = 503
    code = "assistant_unavailable"
    category = "unavailable"
    default_message = "The AI service is temporarily unavailable. Please try again shortly."


class MalformedModelResponseError(LLMError):
    code = "assistant_malformed_response"
    category = "malformed_response"
    default_message = "The AI service returned an answer that could not be used."


class ContextBuildError(AppError):
    status_code = 500
    code = "context_build_failed"
    category = "context_build"
    default_message = "The product information could not be prepared."


class RetrievalError(ServiceUnavailableError):
    code = "retrieval_unavailable"
    category = "retrieval"
    default_message = "Product search is temporarily unavailable."


class ResponseValidationError(LLMError):
    code = "assistant_validation_failed"
    category = "validation"
    default_message = "The answer could not be verified against the product catalogue."


def error_category(exc: BaseException) -> str:
    """Stable, low-cardinality label for logs."""
    return getattr(exc, "category", None) or getattr(exc, "code", None) or type(exc).__name__

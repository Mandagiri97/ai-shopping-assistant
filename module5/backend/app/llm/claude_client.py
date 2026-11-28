"""Async client for the Anthropic Messages API (official `anthropic` SDK).

Design rules:
  * The API key is read from settings (ANTHROPIC_API_KEY) and handed straight to the SDK. It is
    never logged, never put in an error message and never returned to a client.
  * The model name comes from settings. There is no default and no fallback model.
  * Structured output uses a forced tool call: the model must answer by calling one named tool
    whose input_schema is our JSON schema. Callers still validate the result with Pydantic.
  * We do our own retries (the SDK's are switched off) so the behaviour is explicit and testable:
    only transient failures are retried (rate limit, timeout, connection error, 5xx/overloaded,
    408/409), with capped exponential backoff. Authentication, permission and invalid-request
    errors are permanent and are raised immediately.
  * Exceptions from the SDK are translated to our LLMError family. Only the exception *class* is
    logged, never its message (which could echo request content).
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

import anthropic

from app.core.config import Settings
from app.llm.errors import (
    AssistantNotConfiguredError,
    LLMAuthenticationError,
    LLMError,
    LLMRateLimitError,
    LLMRequestError,
    LLMTimeoutError,
    LLMUnavailableError,
    MalformedModelResponseError,
    error_category,
)
from app.llm.types import LLMUsage, StructuredResult

logger = logging.getLogger(__name__)

MAX_BACKOFF_SECONDS = 8.0
MAX_RETRY_AFTER_SECONDS = 10.0
_TRANSIENT = (LLMRateLimitError, LLMTimeoutError, LLMUnavailableError)


class ClaudeClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        max_tokens: int = 1024,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        retry_base_delay: float = 0.5,
        sdk_client: Any | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not isinstance(api_key, str) or not api_key.strip():
            logger.error("claude_not_configured", extra={"missing_setting": "ANTHROPIC_API_KEY"})
            raise AssistantNotConfiguredError()
        if not isinstance(model, str) or not model.strip():
            logger.error("claude_not_configured", extra={"missing_setting": "ANTHROPIC_MODEL"})
            raise AssistantNotConfiguredError()
        self._model = model.strip()
        self._max_tokens = max_tokens
        self._max_retries = max_retries
        self._retry_base_delay = retry_base_delay
        self._sleep = sleep
        # max_retries=0: retries are ours (see module docstring).
        self._sdk = sdk_client or anthropic.AsyncAnthropic(
            api_key=api_key.strip(), timeout=timeout_seconds, max_retries=0
        )

    @classmethod
    def from_settings(cls, settings: Settings, **overrides: Any) -> "ClaudeClient":
        key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else ""
        return cls(
            api_key=key,
            model=settings.anthropic_model or "",
            max_tokens=settings.anthropic_max_tokens,
            timeout_seconds=settings.anthropic_timeout_seconds,
            max_retries=settings.anthropic_max_retries,
            retry_base_delay=settings.anthropic_retry_base_delay_seconds,
            **overrides,
        )

    @property
    def model(self) -> str:
        return self._model

    async def aclose(self) -> None:
        close = getattr(self._sdk, "close", None)
        if close is not None:
            result = close()
            if inspect.isawaitable(result):
                await result

    # ------------------------------------------------------------------ public API

    async def generate_structured(
        self,
        *,
        system: str,
        user_content: str,
        tool_name: str,
        tool_description: str,
        input_schema: dict[str, Any],
        max_tokens: int | None = None,
    ) -> StructuredResult:
        request = {
            "model": self._model,
            "max_tokens": max_tokens or self._max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user_content}],
            "tools": [
                {"name": tool_name, "description": tool_description, "input_schema": input_schema}
            ],
            "tool_choice": {"type": "tool", "name": tool_name},
        }
        started = time.perf_counter()
        attempts = 0
        while True:
            attempts += 1
            try:
                response = await self._sdk.messages.create(**request)
                break
            except Exception as exc:  # noqa: BLE001 - translated below; CancelledError is not an Exception
                error = self._translate(exc)
                if not isinstance(error, _TRANSIENT) or attempts > self._max_retries:
                    logger.warning(
                        "claude_request_failed",
                        extra={
                            "llm_model": self._model,
                            "error_category": error_category(error),
                            "attempts": attempts,
                            "duration_ms": _ms(started),
                        },
                    )
                    raise error from exc
                delay = self._delay(attempts, exc)
                logger.warning(
                    "claude_request_retry",
                    extra={
                        "llm_model": self._model,
                        "error_category": error_category(error),
                        "attempt": attempts,
                        "retry_in_seconds": delay,
                    },
                )
                await self._sleep(delay)

        data = self._extract_tool_input(response, tool_name)
        usage = LLMUsage(
            model=_str(getattr(response, "model", None)) or self._model,
            input_tokens=_int(getattr(getattr(response, "usage", None), "input_tokens", None)),
            output_tokens=_int(getattr(getattr(response, "usage", None), "output_tokens", None)),
            duration_ms=_ms(started),
            attempts=attempts,
        )
        logger.info(
            "claude_request_completed",
            extra={
                "llm_model": usage.model,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "claude_ms": usage.duration_ms,
                "attempts": attempts,
            },
        )
        return StructuredResult(data=data, usage=usage)

    # ------------------------------------------------------------------ internals

    def _extract_tool_input(self, response: Any, tool_name: str) -> dict[str, Any]:
        blocks = getattr(response, "content", None)
        if not isinstance(blocks, (list, tuple)):
            raise MalformedModelResponseError()
        if getattr(response, "stop_reason", None) == "max_tokens":
            # The tool input would be cut off mid-JSON: never use a truncated answer.
            logger.warning("claude_response_truncated", extra={"llm_model": self._model})
            raise MalformedModelResponseError()
        for block in blocks:
            if getattr(block, "type", None) == "tool_use" and getattr(block, "name", None) == tool_name:
                payload = getattr(block, "input", None)
                if isinstance(payload, dict):
                    return payload
                break
        logger.warning("claude_response_without_tool_call", extra={"llm_model": self._model})
        raise MalformedModelResponseError()

    @staticmethod
    def _translate(exc: Exception) -> LLMError:
        if isinstance(exc, LLMError):
            return exc
        if isinstance(exc, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
            return LLMAuthenticationError()
        if isinstance(exc, anthropic.RateLimitError):
            return LLMRateLimitError()
        if isinstance(exc, anthropic.APITimeoutError):  # subclass of APIConnectionError: test first
            return LLMTimeoutError()
        if isinstance(exc, anthropic.APIConnectionError):
            return LLMUnavailableError()
        if isinstance(exc, anthropic.APIStatusError):
            status = getattr(exc, "status_code", 0)
            if status in (401, 403):
                return LLMAuthenticationError()
            if status == 429:
                return LLMRateLimitError()
            if status in (408, 409) or status >= 500:  # 529 = overloaded
                return LLMUnavailableError()
            return LLMRequestError()
        return LLMError()  # unexpected: not retried, never leaked

    def _delay(self, attempt: int, exc: Exception) -> float:
        backoff = min(self._retry_base_delay * (2 ** (attempt - 1)), MAX_BACKOFF_SECONDS)
        headers = getattr(getattr(exc, "response", None), "headers", None)
        if headers is not None:
            try:
                hinted = float(headers.get("retry-after"))
            except (TypeError, ValueError):
                hinted = None
            if hinted is not None and hinted > 0:
                return min(max(hinted, backoff), MAX_RETRY_AFTER_SECONDS)
        return backoff


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None

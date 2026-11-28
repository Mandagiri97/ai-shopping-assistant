"""Fakes for Module 5 tests. No network, no real Anthropic key, no paid calls."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import anthropic
import httpx

from app.llm.types import LLMUsage, StructuredResult
from app.services.intent_service import TOOL_NAME as INTENT_TOOL
from app.services.rag_service import TOOL_NAME as RAG_TOOL

FAKE_KEY = "sk-ant-test-SECRET-123"  # looks like a key on purpose: tests assert it never leaks
REQUEST = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


# --------------------------------------------------------------------------- fake LLMClient

def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return list(value) if isinstance(value, list) else [value]


class FakeLLMClient:
    """Scripted stand-in for ClaudeClient. `intent` and `answer` are the tool inputs to return
    (a dict, an Exception to raise, or a list of those used in order; the LAST one repeats).
    An unscripted call fails the test loudly."""

    model = "fake-claude-model"

    def __init__(self, *, intent: Any = None, answer: Any = None) -> None:
        self.queues = {INTENT_TOOL: _as_list(intent), RAG_TOOL: _as_list(answer)}
        self.calls: list[SimpleNamespace] = []

    def calls_for(self, tool_name: str) -> list[SimpleNamespace]:
        return [c for c in self.calls if c.tool_name == tool_name]

    async def generate_structured(self, *, system, user_content, tool_name, tool_description, input_schema, max_tokens=None):
        self.calls.append(SimpleNamespace(
            tool_name=tool_name, system=system, user_content=user_content,
            input_schema=input_schema, max_tokens=max_tokens,
        ))
        queue = self.queues.get(tool_name)
        if not queue:
            raise AssertionError(f"unexpected LLM call for tool {tool_name!r}")
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, BaseException):
            raise item
        return StructuredResult(
            data=dict(item),
            usage=LLMUsage(model=self.model, input_tokens=100, output_tokens=50, duration_ms=12.5),
        )


def intent_payload(**overrides: Any) -> dict[str, Any]:
    base = {
        "intent_type": "product_search",
        "asks_specification": False,
        "asks_recommendation": False,
        "unrelated_to_shopping": False,
    }
    base.update(overrides)
    return base


def answer_payload(answer: str, ids: tuple[str, ...] | list[str] = (), **extra: Any) -> dict[str, Any]:
    return {"answer": answer, "recommended_product_ids": list(ids), **extra}


# --------------------------------------------------------------------------- fake Anthropic SDK

class FakeSDK:
    """Mimics `AsyncAnthropic`: `.messages.create(**kwargs)` returns/raises the scripted items."""

    def __init__(self, *script: Any) -> None:
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []
        self.messages = self
        self.closed = False

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if not self.script:
            raise AssertionError("unexpected SDK call")
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    async def close(self) -> None:
        self.closed = True


def sdk_response(data: dict[str, Any] | None = None, *, tool_name: str = "t", stop_reason: str = "tool_use",
                 model: str = "test-model", usage: tuple[int, int] = (11, 7), content: list[Any] | None = None) -> Any:
    blocks = content if content is not None else [
        SimpleNamespace(type="tool_use", name=tool_name, input={"a": 1} if data is None else data)
    ]
    return SimpleNamespace(
        content=blocks, stop_reason=stop_reason, model=model,
        usage=SimpleNamespace(input_tokens=usage[0], output_tokens=usage[1]),
    )


def status_error(cls: type[anthropic.APIStatusError], status: int, headers: dict[str, str] | None = None) -> Exception:
    """A real anthropic exception whose message contains the fake key (it must never leak)."""
    response = httpx.Response(status, request=REQUEST, headers=headers)
    return cls(f"upstream said no for {FAKE_KEY}", response=response, body=None)


def timeout_error() -> Exception:
    return anthropic.APITimeoutError(request=REQUEST)


def connection_error() -> Exception:
    return anthropic.APIConnectionError(request=REQUEST)


# --------------------------------------------------------------------------- fake catalogue lookup

class FakeCatalogue:
    def __init__(self, brands=("Aerion", "Forge", "Pixelon", "BeatBud"), categories=("headphones", "laptop", "smartphone")):
        self._brands = {b.lower(): b for b in brands}
        self._categories = sorted(categories)

    async def resolve_brand(self, name: str):
        return self._brands.get(name.strip().lower())

    async def category_names(self):
        return list(self._categories)

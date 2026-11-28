"""Small, provider-neutral types shared by the AI services."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class LLMUsage:
    model: str
    input_tokens: int | None
    output_tokens: int | None
    duration_ms: float
    attempts: int = 1


@dataclass(frozen=True)
class StructuredResult:
    data: dict[str, Any]  # the validated-by-nobody-yet tool input; callers validate with Pydantic
    usage: LLMUsage


class LLMClient(Protocol):
    """What IntentService and RAGService need. ClaudeClient implements it; tests use a fake."""

    @property
    def model(self) -> str: ...

    async def generate_structured(
        self,
        *,
        system: str,
        user_content: str,
        tool_name: str,
        tool_description: str,
        input_schema: dict[str, Any],
        max_tokens: int | None = None,
    ) -> StructuredResult: ...

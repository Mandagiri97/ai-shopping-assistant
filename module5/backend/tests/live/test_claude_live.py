"""OPTIONAL: talks to the REAL Anthropic API (costs a little money).

Skipped unless ALL of these are set in the environment (not read from .env, on purpose):
    RUN_LIVE_CLAUDE_TESTS=1   ANTHROPIC_API_KEY=<your key>   ANTHROPIC_MODEL=<model id>
Run:  pytest tests/live -m live -v
The regular suite never makes a paid call.
"""
import os

import pytest

from app.core.config import Settings
from app.llm.claude_client import ClaudeClient
from app.services.intent_service import IntentService
from tests.llm_fakes import FakeCatalogue

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not (os.getenv("RUN_LIVE_CLAUDE_TESTS") == "1" and os.getenv("ANTHROPIC_API_KEY") and os.getenv("ANTHROPIC_MODEL")),
        reason="live Claude tests are opt-in: set RUN_LIVE_CLAUDE_TESTS=1, ANTHROPIC_API_KEY and ANTHROPIC_MODEL",
    ),
]


@pytest.fixture
async def claude():
    client = ClaudeClient.from_settings(Settings(_env_file=None))
    yield client
    await client.aclose()


async def test_real_api_returns_a_structured_tool_result(claude):
    result = await claude.generate_structured(
        system="Call the tool with status set to ok.",
        user_content="ping",
        tool_name="report_status",
        tool_description="Report status.",
        input_schema={"type": "object", "properties": {"status": {"type": "string"}}, "required": ["status"]},
        max_tokens=100,
    )
    assert isinstance(result.data.get("status"), str)
    assert result.usage.input_tokens and result.usage.output_tokens


async def test_real_api_extracts_a_sensible_intent(claude):
    result = await IntentService(claude, FakeCatalogue()).analyze("Suggest a laptop under 80000 for programming")
    intent = result.intent
    assert not result.fallback_used and intent.category == "laptop" and intent.max_budget == 80000
    assert intent.needs_retrieval

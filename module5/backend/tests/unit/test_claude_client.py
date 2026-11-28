"""ClaudeClient with a fake SDK: no network, no real key. Exceptions are the real anthropic classes."""
import logging

import anthropic
import pytest

from app.core.config import Settings
from app.llm import errors as E
from app.llm.claude_client import ClaudeClient
from tests.llm_fakes import FAKE_KEY, FakeSDK, connection_error, sdk_response, status_error, timeout_error


def make(sdk, **kw):
    sleeps: list[float] = []

    async def sleep(delay):
        sleeps.append(delay)

    kw.setdefault("max_retries", 2)
    client = ClaudeClient(api_key=FAKE_KEY, model="test-model", sdk_client=sdk, sleep=sleep, retry_base_delay=0.5, **kw)
    return client, sleeps


async def call(client):
    return await client.generate_structured(
        system="sys", user_content="hello", tool_name="t", tool_description="d", input_schema={"type": "object"}
    )


# ---------------------------------------------------------------- configuration

@pytest.mark.parametrize("key,model", [("", "m"), ("   ", "m"), ("k", ""), ("k", "  ")])
def test_missing_key_or_model_is_not_configured(key, model):
    with pytest.raises(E.AssistantNotConfiguredError) as info:
        ClaudeClient(api_key=key, model=model, sdk_client=FakeSDK())
    assert info.value.status_code == 503 and info.value.code == "assistant_not_configured"


def test_from_settings_requires_both_values():
    with pytest.raises(E.AssistantNotConfiguredError):
        ClaudeClient.from_settings(Settings(_env_file=None))
    with pytest.raises(E.AssistantNotConfiguredError):
        ClaudeClient.from_settings(Settings(_env_file=None, anthropic_api_key="k"))  # no model: no fallback


async def test_from_settings_passes_configuration_through():
    s = Settings(_env_file=None, anthropic_api_key=FAKE_KEY, anthropic_model="cfg-model", anthropic_max_tokens=300)
    sdk = FakeSDK(sdk_response())
    client = ClaudeClient.from_settings(s, sdk_client=sdk)
    await call(client)
    assert client.model == "cfg-model"
    assert sdk.calls[0]["model"] == "cfg-model" and sdk.calls[0]["max_tokens"] == 300


async def test_from_settings_builds_the_real_sdk_client_without_network():
    s = Settings(_env_file=None, anthropic_api_key=FAKE_KEY, anthropic_model="cfg-model")
    client = ClaudeClient.from_settings(s)  # constructing the SDK client makes no request
    assert client.model == "cfg-model"
    await client.aclose()


# ---------------------------------------------------------------- success

async def test_success_returns_tool_input_usage_and_forces_the_tool():
    sdk = FakeSDK(sdk_response({"x": 1}, usage=(11, 7), model="served-model"))
    client, sleeps = make(sdk)
    result = await call(client)
    assert result.data == {"x": 1} and not sleeps
    assert (result.usage.input_tokens, result.usage.output_tokens, result.usage.attempts) == (11, 7, 1)
    assert result.usage.model == "served-model" and result.usage.duration_ms >= 0
    request = sdk.calls[0]
    assert request["tool_choice"] == {"type": "tool", "name": "t"}
    assert request["tools"][0]["name"] == "t" and request["system"] == "sys"
    assert request["messages"] == [{"role": "user", "content": "hello"}]


async def test_max_tokens_can_be_overridden_per_call():
    sdk = FakeSDK(sdk_response())
    client, _ = make(sdk)
    await client.generate_structured(system="s", user_content="u", tool_name="t", tool_description="d",
                                     input_schema={}, max_tokens=77)
    assert sdk.calls[0]["max_tokens"] == 77


# ---------------------------------------------------------------- permanent failures: never retried

@pytest.mark.parametrize("cls,status", [(anthropic.AuthenticationError, 401), (anthropic.PermissionDeniedError, 403)])
async def test_authentication_failures_are_not_retried(cls, status):
    sdk = FakeSDK(status_error(cls, status), sdk_response())
    client, sleeps = make(sdk)
    with pytest.raises(E.LLMAuthenticationError) as info:
        await call(client)
    assert len(sdk.calls) == 1 and not sleeps
    assert info.value.status_code == 502
    assert FAKE_KEY not in info.value.message and "key" not in info.value.message.lower()


@pytest.mark.parametrize("cls,status", [(anthropic.BadRequestError, 400), (anthropic.NotFoundError, 404)])
async def test_invalid_requests_and_unknown_model_are_not_retried(cls, status):
    sdk = FakeSDK(status_error(cls, status))
    client, _ = make(sdk)
    with pytest.raises(E.LLMRequestError):
        await call(client)
    assert len(sdk.calls) == 1


async def test_unexpected_exceptions_are_not_retried_and_not_leaked():
    sdk = FakeSDK(RuntimeError(f"boom {FAKE_KEY}"))
    client, _ = make(sdk)
    with pytest.raises(E.LLMError) as info:
        await call(client)
    assert len(sdk.calls) == 1 and "boom" not in info.value.message and FAKE_KEY not in info.value.message


# ---------------------------------------------------------------- transient failures: retried, bounded

async def test_rate_limit_is_retried_with_exponential_backoff_then_succeeds():
    sdk = FakeSDK(status_error(anthropic.RateLimitError, 429), status_error(anthropic.RateLimitError, 429), sdk_response())
    client, sleeps = make(sdk)
    result = await call(client)
    assert result.usage.attempts == 3 and sleeps == [0.5, 1.0]


async def test_retry_after_header_is_honoured_and_capped():
    sdk = FakeSDK(status_error(anthropic.RateLimitError, 429, {"retry-after": "3"}),
                  status_error(anthropic.RateLimitError, 429, {"retry-after": "999"}), sdk_response())
    client, sleeps = make(sdk)
    await call(client)
    assert sleeps == [3.0, 10.0]


async def test_rate_limit_exhausted_maps_to_429():
    sdk = FakeSDK(*[status_error(anthropic.RateLimitError, 429) for _ in range(3)])
    client, _ = make(sdk)
    with pytest.raises(E.LLMRateLimitError) as info:
        await call(client)
    assert info.value.status_code == 429 and len(sdk.calls) == 3  # 1 try + 2 retries


async def test_timeouts_are_retried_then_map_to_504():
    sdk = FakeSDK(*[timeout_error() for _ in range(3)])
    client, _ = make(sdk)
    with pytest.raises(E.LLMTimeoutError) as info:
        await call(client)
    assert info.value.status_code == 504 and len(sdk.calls) == 3


async def test_connection_error_is_retried_and_can_recover():
    sdk = FakeSDK(connection_error(), sdk_response())
    client, _ = make(sdk)
    assert (await call(client)).usage.attempts == 2


@pytest.mark.parametrize("status", [500, 529])
async def test_server_errors_and_overload_map_to_503_after_retries(status):
    sdk = FakeSDK(*[status_error(anthropic.InternalServerError, status) for _ in range(3)])
    client, _ = make(sdk)
    with pytest.raises(E.LLMUnavailableError) as info:
        await call(client)
    assert info.value.status_code == 503 and len(sdk.calls) == 3


async def test_max_retries_zero_means_a_single_attempt():
    sdk = FakeSDK(status_error(anthropic.RateLimitError, 429), sdk_response())
    client, sleeps = make(sdk, max_retries=0)
    with pytest.raises(E.LLMRateLimitError):
        await call(client)
    assert len(sdk.calls) == 1 and not sleeps


# ---------------------------------------------------------------- unexpected responses

@pytest.mark.parametrize("bad", [
    sdk_response(content=[]),
    sdk_response(content=[type("B", (), {"type": "text", "text": "hi"})()]),
    sdk_response(stop_reason="max_tokens"),  # truncated tool input must never be used
    sdk_response(tool_name="some_other_tool"),
    sdk_response("not a dict"),
    type("R", (), {"content": None})(),
])
async def test_malformed_responses_raise_a_clear_error(bad):
    sdk = FakeSDK(bad)
    client, _ = make(sdk)
    with pytest.raises(E.MalformedModelResponseError) as info:
        await call(client)
    assert info.value.code == "assistant_malformed_response" and len(sdk.calls) == 1


# ---------------------------------------------------------------- logging

async def test_logs_never_contain_the_key_or_provider_error_text(caplog):
    caplog.set_level(logging.DEBUG)
    sdk = FakeSDK(status_error(anthropic.RateLimitError, 429), status_error(anthropic.AuthenticationError, 401))
    client, _ = make(sdk)
    with pytest.raises(E.LLMAuthenticationError):
        await call(client)
    everything = caplog.text + " ".join(str(v) for r in caplog.records for v in r.__dict__.values())
    assert FAKE_KEY not in everything and "upstream said no" not in everything
    names = {r.getMessage() for r in caplog.records}
    assert {"claude_request_retry", "claude_request_failed"} <= names


async def test_success_log_has_model_tokens_and_duration(caplog):
    caplog.set_level(logging.INFO)
    client, _ = make(FakeSDK(sdk_response(usage=(5, 3), model="served")))
    await call(client)
    record = next(r for r in caplog.records if r.getMessage() == "claude_request_completed")
    assert (record.llm_model, record.input_tokens, record.output_tokens) == ("served", 5, 3)
    assert record.claude_ms >= 0


async def test_aclose_closes_the_sdk_client():
    sdk = FakeSDK()
    client, _ = make(sdk)
    await client.aclose()
    assert sdk.closed

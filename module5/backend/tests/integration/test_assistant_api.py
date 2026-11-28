"""POST /api/v1/assistant/chat over HTTP: real routing, DI, middleware and error handlers, with the
Module 4 retrieval stack on fakes and a scripted Claude. No database, no model, no network."""
import logging

import pytest

from app.api.assistant_dependencies import get_claude_client
from app.api.dependencies import get_product_service
from app.api.retrieval_dependencies import get_hybrid_retrieval_service
from app.llm.errors import (
    LLMAuthenticationError, LLMRateLimitError, LLMTimeoutError, LLMUnavailableError, MalformedModelResponseError,
)
from app.vectorstore.errors import EmbeddingError
from tests.assistant_pipeline import build_pipeline
from tests.llm_fakes import FAKE_KEY, FakeLLMClient, answer_payload, intent_payload

URL = "/api/v1/assistant/chat"
INTENT = intent_payload(intent_type="recommendation", category="laptop", max_budget=80000, required_features=["programming"])
ANSWER = answer_payload("The Aerion Campus Air [LAP-2] costs ₹30,000 and is in stock.", ["LAP-2"])


@pytest.fixture
async def wire(app):
    """Installs the fakes through the real dependency graph (only the leaves are replaced)."""
    async def install(llm):
        pipe = await build_pipeline(llm)
        app.dependency_overrides[get_claude_client] = lambda: llm
        app.dependency_overrides[get_product_service] = lambda: pipe.products
        app.dependency_overrides[get_hybrid_retrieval_service] = lambda: pipe.hybrid
        return pipe

    yield install
    app.dependency_overrides.clear()


async def test_complete_request_returns_the_structured_grounded_response(wire, client):
    await wire(FakeLLMClient(intent=INTENT, answer=ANSWER))
    response = await client.post(URL, json={"message": "Suggest a laptop under 80000 for programming", "top_k": 5},
                                 headers={"X-Request-ID": "test-req-1"})
    body = response.json()
    assert response.status_code == 200 and body["request_id"] == "test-req-1" == response.headers["X-Request-ID"]
    assert "Campus Air" in body["answer"] and body["grounded"] is True
    assert body["intent"]["intent_type"] == "recommendation" and body["intent"]["category"] == "laptop"
    assert body["intent"]["max_budget"] == "80000.00"
    (product,) = body["products"]
    assert product["product_id"] == "LAP-2" and product["price"] == "30000.00" and product["availability"] == "in_stock"
    assert isinstance(product["relevance_score"], float)
    assert isinstance(product["rank"], int) and product["rank"] >= 1  # rank is the retrieval position (LAP-3 ranks first here)
    assert body["validation"] == {"status": "passed", "issues": []}
    assert {s["product_id"] for s in body["sources"]} >= {"LAP-2"} and body["comparison"] is None
    assert set(body) == {"answer", "intent", "products", "comparison", "follow_up_questions", "general_advice",
                         "sources", "grounded", "validation", "warnings", "request_id"}


async def test_request_id_is_generated_when_the_client_sends_none(wire, client):
    await wire(FakeLLMClient(intent=INTENT, answer=ANSWER))
    response = await client.post(URL, json={"message": "laptop"})
    assert response.json()["request_id"] == response.headers["X-Request-ID"] and len(response.headers["X-Request-ID"]) >= 8


async def test_off_topic_request_over_http(wire, client):
    llm = FakeLLMClient(intent=intent_payload(intent_type="off_topic", unrelated_to_shopping=True))
    await wire(llm)
    body = (await client.post(URL, json={"message": "what's the capital of France?"})).json()
    assert body["products"] == [] and body["validation"]["status"] == "not_applicable" and len(llm.calls) == 1


async def test_fallback_is_visible_to_the_client(wire, client):
    await wire(FakeLLMClient(intent=INTENT, answer=answer_payload("The Ghost [LAP-404] is superb.", ["LAP-404"])))
    body = (await client.post(URL, json={"message": "laptop"})).json()
    assert body["validation"]["status"] == "fallback" and "unknown_product_id" in body["validation"]["issues"]
    assert body["products"] and all(p["product_id"] != "LAP-404" for p in body["products"])


# ---------------------------------------------------------------- request validation

@pytest.mark.parametrize("payload", [
    {}, {"message": ""}, {"message": "   "}, {"message": "x" * 1001}, {"message": "a", "top_k": 0},
    {"message": "a", "top_k": 21}, {"message": "a", "top_k": "many"}, {"message": "a", "bogus": 1}, {"message": 5},
])
async def test_invalid_requests_are_rejected_before_any_model_call(wire, client, payload):
    llm = FakeLLMClient(intent=INTENT, answer=ANSWER)
    await wire(llm)
    response = await client.post(URL, json=payload)
    assert response.status_code == 422 and response.json()["error"]["code"] == "validation_error" and llm.calls == []


# ---------------------------------------------------------------- error mapping

@pytest.mark.parametrize("error,status,code", [
    (LLMRateLimitError(), 429, "assistant_rate_limited"),
    (LLMTimeoutError(), 504, "assistant_timeout"),
    (LLMUnavailableError(), 503, "assistant_unavailable"),
    (LLMAuthenticationError(), 502, "assistant_upstream_error"),
])
async def test_claude_failures_map_to_clean_http_errors(wire, client, error, status, code):
    await wire(FakeLLMClient(intent=error))
    response = await client.post(URL, json={"message": "laptop"}, headers={"X-Request-ID": "err-1"})
    body = response.json()
    assert response.status_code == status and body["error"]["code"] == code and body["error"]["request_id"] == "err-1"
    text = response.text.lower()
    assert FAKE_KEY.lower() not in text and "traceback" not in text and "anthropic" not in text and "api key" not in text


async def test_malformed_answer_without_products_is_a_502(wire, client):
    llm = FakeLLMClient(intent=intent_payload(intent_type="general_shopping_question"), answer=MalformedModelResponseError())
    await wire(llm)
    response = await client.post(URL, json={"message": "what RAM do I need?"})
    assert response.status_code == 502 and response.json()["error"]["code"] == "assistant_malformed_response"


async def test_retrieval_outage_is_a_503_and_not_masked(wire, client, app):
    await wire(FakeLLMClient(intent=INTENT, answer=ANSWER))

    class Down:
        async def search(self, *a, **k):
            raise EmbeddingError()

    app.dependency_overrides[get_hybrid_retrieval_service] = lambda: Down()
    response = await client.post(URL, json={"message": "laptop"})
    assert response.status_code == 503 and response.json()["error"]["code"] == "embedding_unavailable"


async def test_unexpected_retrieval_exception_becomes_a_generic_503(wire, client, app):
    await wire(FakeLLMClient(intent=INTENT, answer=ANSWER))

    class Boom:
        async def search(self, *a, **k):
            raise RuntimeError("password=hunter2 stack details")

    app.dependency_overrides[get_hybrid_retrieval_service] = lambda: Boom()
    response = await client.post(URL, json={"message": "laptop"})
    assert response.status_code == 503 and response.json()["error"]["code"] == "retrieval_unavailable"
    assert "hunter2" not in response.text


async def test_missing_api_key_gives_503_without_touching_the_database(client):
    # No overrides at all: the real dependency resolves the (unset) key first and fails fast.
    response = await client.post(URL, json={"message": "laptop"})
    body = response.json()
    assert response.status_code == 503 and body["error"]["code"] == "assistant_not_configured"
    assert "ANTHROPIC" not in response.text and "key" not in body["error"]["message"].lower()


async def test_other_endpoints_still_work_without_an_api_key(client):
    assert (await client.get("/health")).status_code == 200


async def test_logs_for_a_request_do_not_contain_the_message_or_keys(wire, client, caplog):
    caplog.set_level(logging.DEBUG)
    await wire(FakeLLMClient(intent=INTENT, answer=ANSWER))
    await client.post(URL, json={"message": "my confidential project orchid"})
    everything = caplog.text + " ".join(str(v) for r in caplog.records for v in r.__dict__.values())
    assert "orchid" not in everything and FAKE_KEY not in everything
    assert any(r.getMessage() == "assistant_request_completed" for r in caplog.records)

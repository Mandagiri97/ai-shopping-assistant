"""AssistantService behaviour with the real hybrid retrieval stack on fakes and a scripted Claude."""
import logging
from decimal import Decimal

import pytest

from app.core.exceptions import BadRequestError
from app.llm.errors import (
    LLMAuthenticationError, LLMRateLimitError, MalformedModelResponseError, ResponseValidationError, RetrievalError,
)
from app.vectorstore.errors import EmbeddingError
from tests.assistant_pipeline import build_pipeline
from tests.llm_fakes import FakeLLMClient, answer_payload, intent_payload

LAPTOP_INTENT = intent_payload(intent_type="recommendation", category="laptop", max_budget=80000,
                               required_features=["programming"], asks_recommendation=True,
                               search_text="laptop for programming")
GOOD_ANSWER = answer_payload(
    "The Aerion Campus Air [LAP-2] costs ₹30,000 and is in stock. It is a lightweight student laptop.", ["LAP-2"],
    follow_up_questions=["Do you need a dedicated graphics card?"])


async def chat(pipe, message="Suggest a laptop under 80000 for programming", top_k=None):
    return await pipe.service.chat(message, top_k=top_k, request_id="req-123")


# ---------------------------------------------------------------- happy path

async def test_recommendation_is_grounded_in_postgresql_values():
    llm = FakeLLMClient(intent=LAPTOP_INTENT, answer=GOOD_ANSWER)
    pipe = await build_pipeline(llm)
    r = await chat(pipe)
    assert r.request_id == "req-123" and r.grounded and r.validation.status == "passed"
    assert [p.product_id for p in r.products] == ["LAP-2"]
    product = r.products[0]
    assert product.price == Decimal("30000.00") and product.availability.value == "in_stock"
    assert product.name == "Campus Air" and product.relevance_score is not None and product.rank is not None
    assert r.intent.category == "laptop" and r.intent.max_budget == Decimal("80000.00")
    assert r.follow_up_questions == ["Do you need a dedicated graphics card?"]
    assert {s.product_id for s in r.sources} >= {"LAP-2"} and all(s.data_source == "postgresql" for s in r.sources)


async def test_intent_filters_reach_hybrid_retrieval_and_nothing_is_duplicated():
    llm = FakeLLMClient(intent=intent_payload(intent_type="product_search", category="laptops", brand="aerion",
                                              min_budget=20000, max_budget=60000, availability="in_stock",
                                              required_features=["lightweight"], search_text="student laptop"),
                        answer=GOOD_ANSWER)
    pipe = await build_pipeline(llm)
    await chat(pipe, top_k=7)
    (query, kwargs), = pipe.spy.calls
    assert query == "student laptop lightweight"
    assert kwargs == {"category": "laptop", "brand": "Aerion", "min_price": Decimal("20000.00"),
                      "max_price": Decimal("60000.00"), "availability": "in_stock", "top_k": 7}


async def test_the_model_sees_only_postgresql_rows_for_the_retrieved_products():
    llm = FakeLLMClient(intent=LAPTOP_INTENT, answer=GOOD_ANSWER)
    pipe = await build_pipeline(llm)
    await chat(pipe)
    content = llm.calls_for("answer_shopping_question")[0].user_content
    assert '"product_id":"LAP-2"' in content and '"price_inr":"30000.00"' in content
    assert "PHN-1" not in content  # category filter was applied before context building


async def test_default_top_k_is_used_when_the_request_has_none():
    llm = FakeLLMClient(intent=LAPTOP_INTENT, answer=GOOD_ANSWER)
    pipe = await build_pipeline(llm)
    await chat(pipe)
    assert pipe.spy.calls[0][1]["top_k"] == 5


# ---------------------------------------------------------------- validation outcomes

async def test_unsupported_claims_are_repaired_and_reported():
    answer = answer_payload("The Campus Air [LAP-2] is in stock. It costs ₹99,999. A fine laptop for students.", ["LAP-2"])
    pipe = await build_pipeline(FakeLLMClient(intent=LAPTOP_INTENT, answer=answer))
    r = await chat(pipe)
    assert r.validation.status == "repaired" and r.validation.issues == ["price_mismatch"]
    assert "99,999" not in r.answer and "in stock" in r.answer and r.grounded


async def test_hallucinated_product_is_never_returned():
    answer = answer_payload("Buy the Campus Air [LAP-2]. Also the Ghost Pro [LAP-404] is superb.", ["LAP-2", "LAP-404"])
    r = await chat(await build_pipeline(FakeLLMClient(intent=LAPTOP_INTENT, answer=answer)))
    assert [p.product_id for p in r.products] == ["LAP-2"] and "LAP-404" not in r.answer
    assert "unknown_product_id" in r.validation.issues


async def test_out_of_stock_product_cannot_be_called_available():
    answer = answer_payload("The Dev Slim [LAP-3] is in stock and ready to ship.", ["LAP-3"])
    r = await chat(await build_pipeline(FakeLLMClient(intent=LAPTOP_INTENT, answer=answer)))
    assert r.validation.status == "fallback" and "availability_mismatch" in r.validation.issues
    listed = {p.product_id: p.availability.value for p in r.products}
    assert listed["LAP-3"] == "out_of_stock"  # the truth, taken from PostgreSQL
    assert "ready to ship" not in r.answer and "currently out of stock" in r.answer


async def test_unusable_answer_is_replaced_by_a_database_built_fallback():
    answer = answer_payload("The Ghost [LAP-404] costs ₹1.", ["LAP-404"])
    r = await chat(await build_pipeline(FakeLLMClient(intent=LAPTOP_INTENT, answer=answer)))
    assert r.validation.status == "fallback" and r.grounded
    assert r.answer.startswith("Here are the closest matches") and "₹30,000" in r.answer
    assert {p.product_id for p in r.products} <= {"LAP-1", "LAP-2", "LAP-3"}


async def test_malformed_model_answer_falls_back_when_products_exist():
    pipe = await build_pipeline(FakeLLMClient(intent=LAPTOP_INTENT, answer={"answer": ""}))
    r = await chat(pipe)
    assert r.validation.status == "fallback" and r.validation.issues == ["malformed_model_output"] and r.products


async def test_validator_crash_is_a_clear_error_not_a_silent_pass():
    class Broken:
        def validate(self, *a, **k):
            raise RuntimeError("bug")

    pipe = await build_pipeline(FakeLLMClient(intent=LAPTOP_INTENT, answer=GOOD_ANSWER), validator=Broken())
    with pytest.raises(ResponseValidationError):
        await chat(pipe)


async def test_comparison_is_returned_with_verified_cells_only():
    comparison = {"product_ids": ["LAP-1", "LAP-2"], "summary": "Campus Air [LAP-2] is cheaper.",
                  "rows": [{"attribute": "Price", "values": {"LAP-1": "₹90,000", "LAP-2": "₹30,000"}},
                           {"attribute": "Availability", "values": {"LAP-1": "Out of stock", "LAP-2": "In stock"}}]}
    llm = FakeLLMClient(
        intent=intent_payload(intent_type="product_comparison", comparison_products=["Titan G1", "Campus Air"]),
        answer=answer_payload("Here is the comparison.", ["LAP-1", "LAP-2"], comparison=comparison))
    r = await chat(await build_pipeline(llm), "Compare Titan G1 and Campus Air")
    rows = {row.attribute: row.values for row in r.comparison.rows}
    assert rows["Price"] == {"LAP-1": "₹90,000", "LAP-2": "₹30,000"}
    assert rows["Availability"] == {"LAP-2": "In stock"}  # LAP-1 is in stock in the DB: the cell was wrong
    assert r.validation.status == "repaired"


# ---------------------------------------------------------------- paths that skip retrieval or Claude

async def test_off_topic_uses_no_retrieval_and_no_generation_call():
    llm = FakeLLMClient(intent=intent_payload(intent_type="off_topic", unrelated_to_shopping=True))  # no answer scripted
    pipe = await build_pipeline(llm)
    r = await chat(pipe, "write me a poem")
    assert pipe.spy.calls == [] and len(llm.calls) == 1  # only the intent call
    assert r.products == [] and r.validation.status == "not_applicable" and "catalogue" in r.answer and r.grounded


async def test_category_the_store_does_not_sell_is_answered_deterministically():
    llm = FakeLLMClient(intent=intent_payload(intent_type="product_search", category="refrigerator"))
    pipe = await build_pipeline(llm)
    r = await chat(pipe, "I need a fridge")
    assert pipe.spy.calls == [] and "refrigerator" in r.answer and "laptop" in r.answer
    assert r.intent.unsupported_category == "refrigerator"


async def test_no_matching_products_gives_a_helpful_deterministic_answer():
    llm = FakeLLMClient(intent=intent_payload(category="laptop", max_budget=1000, brand="Aerion"))
    pipe = await build_pipeline(llm)
    r = await chat(pipe)
    assert len(llm.calls) == 1 and r.products == [] and "couldn't find" in r.answer
    assert any("budget" in q for q in r.follow_up_questions)


async def test_unknown_brand_still_retrieves_and_tells_the_model():
    llm = FakeLLMClient(intent=intent_payload(category="smartphone", brand="Apple"),
                        answer=answer_payload("We don't carry Apple. The Pix Pro [PHN-1] is an alternative.", ["PHN-1"]))
    pipe = await build_pipeline(llm)
    r = await chat(pipe, "Apple phones")
    assert pipe.spy.calls[0][1]["brand"] is None and r.intent.unsupported_brand == "Apple"
    assert '"unsupported_brand":"Apple"' in llm.calls_for("answer_shopping_question")[0].user_content


async def test_general_question_skips_retrieval_and_rejects_product_claims():
    llm = FakeLLMClient(
        intent=intent_payload(intent_type="general_shopping_question"),
        answer=answer_payload("16GB of RAM is a good baseline for programming. The Titan [LAP-1] costs ₹90,000.",
                              general_advice="Prefer an SSD."))
    pipe = await build_pipeline(llm)
    r = await chat(pipe, "How much RAM do I need for programming?")
    assert pipe.spy.calls == [] and r.validation.status == "repaired"
    assert "LAP-1" not in r.answer and "baseline" in r.answer and r.general_advice == "Prefer an SSD."
    assert r.products == []


# ---------------------------------------------------------------- failures

@pytest.mark.parametrize("error", [LLMRateLimitError(), LLMAuthenticationError()])
async def test_claude_failures_surface_and_leave_data_untouched(error):
    pipe = await build_pipeline(FakeLLMClient(intent=LAPTOP_INTENT, answer=error))
    before_rows, before_index = {k: dict(v.__dict__) for k, v in pipe.repo.rows.items()}, dict(pipe.store.docs)
    upserts_before = pipe.store.upsert_calls
    with pytest.raises(type(error)):
        await chat(pipe)
    assert pipe.repo.writes == [] and {k: dict(v.__dict__) for k, v in pipe.repo.rows.items()} == before_rows
    assert pipe.store.docs == before_index and pipe.store.upsert_calls == upserts_before  # index untouched


async def test_intent_call_failure_surfaces():
    pipe = await build_pipeline(FakeLLMClient(intent=LLMRateLimitError()))
    with pytest.raises(LLMRateLimitError):
        await chat(pipe)
    assert pipe.spy.calls == []


async def test_malformed_answer_without_products_to_fall_back_on_is_an_error():
    llm = FakeLLMClient(intent=intent_payload(intent_type="general_shopping_question"), answer=MalformedModelResponseError())
    with pytest.raises(MalformedModelResponseError):
        await chat(await build_pipeline(llm))


async def test_known_retrieval_errors_pass_through_and_unknown_ones_are_wrapped():
    pipe = await build_pipeline(FakeLLMClient(intent=LAPTOP_INTENT, answer=GOOD_ANSWER))
    pipe.spy.error = EmbeddingError()
    with pytest.raises(EmbeddingError):
        await chat(pipe)
    pipe.spy.error = BadRequestError("bad")
    with pytest.raises(BadRequestError):
        await chat(pipe)
    pipe.spy.error = ConnectionError("db down with password=hunter2")
    with pytest.raises(RetrievalError) as info:
        await chat(pipe)
    assert "hunter2" not in info.value.message


# ---------------------------------------------------------------- observability

async def test_structured_log_has_the_required_fields_and_no_customer_text(caplog):
    caplog.set_level(logging.INFO)
    secret_message = "Suggest a laptop for my secret project nightingale"
    pipe = await build_pipeline(FakeLLMClient(intent=LAPTOP_INTENT, answer=GOOD_ANSWER))
    await pipe.service.chat(secret_message, top_k=3, request_id="req-9")
    record = next(r for r in caplog.records if r.getMessage() == "assistant_request_completed")
    assert record.intent_type == "recommendation" and record.retrieved_count == 2  # LAP-2 and LAP-3 (<= 80000)
    assert record.llm_model == "fake-claude-model" and record.claude_calls == 2
    assert (record.input_tokens, record.output_tokens) == (200, 100)
    assert record.validation_outcome == "passed" and record.retrieval_ms >= 0 and record.total_ms >= record.retrieval_ms
    assert record.claude_ms == 25.0
    everything = caplog.text + " ".join(str(v) for r in caplog.records for v in r.__dict__.values())
    assert "nightingale" not in everything


async def test_failure_is_logged_with_an_error_category(caplog):
    caplog.set_level(logging.INFO)
    pipe = await build_pipeline(FakeLLMClient(intent=LAPTOP_INTENT, answer=LLMRateLimitError()))
    with pytest.raises(LLMRateLimitError):
        await chat(pipe)
    record = next(r for r in caplog.records if r.getMessage() == "assistant_request_failed")
    assert record.error_category == "rate_limit" and record.validation_outcome == "error"

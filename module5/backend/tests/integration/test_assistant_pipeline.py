"""Stage-by-stage integration: each Module 5 stage feeds the next, on the real Module 4 stack (fakes underneath)."""
import json
from decimal import Decimal

from app.services.context_builder import ContextBuilder
from app.services.intent_service import IntentService
from app.services.rag_service import RAGService
from app.services.response_validator import ResponseValidator
from tests.assistant_pipeline import build_pipeline
from tests.llm_fakes import FakeLLMClient, answer_payload, intent_payload

MESSAGE = "Suggest a laptop under 60000 for programming"
INTENT = intent_payload(intent_type="recommendation", category="laptops", max_budget=60000,
                        required_features=["programming"], asks_recommendation=True,
                        search_text="laptop for programming")
ANSWER = answer_payload("The Aerion Dev Slim [LAP-3] suits programming but is out of stock. "
                        "The Aerion Campus Air [LAP-2] costs ₹30,000 and is in stock.", ["LAP-2", "LAP-3"])


async def test_stage1_query_to_intent():
    pipe = await build_pipeline(FakeLLMClient(intent=INTENT))
    result = await IntentService(FakeLLMClient(intent=INTENT), pipe.products).analyze(MESSAGE)
    assert result.intent.category == "laptop" and result.intent.max_budget == Decimal("60000.00")
    assert result.intent.required_features == ["programming"] and result.intent.needs_retrieval


async def test_stage2_intent_to_hybrid_retrieval():
    llm = FakeLLMClient(intent=INTENT)
    pipe = await build_pipeline(llm)
    intent = (await IntentService(llm, pipe.products).analyze(MESSAGE)).intent
    result = await pipe.hybrid.search(
        "laptop for programming", category=intent.category, min_price=intent.min_budget,
        max_price=intent.max_budget, top_k=5)
    ids = [h.product.product_id for h in result.items]
    assert set(ids) == {"LAP-2", "LAP-3"} and ids[0] == "LAP-3"  # "programming" ranks the developer laptop first
    assert all(h.product.price <= Decimal("60000") for h in result.items)


async def test_stage3_retrieval_to_context_uses_postgresql_values():
    pipe = await build_pipeline(FakeLLMClient(intent=INTENT))
    result = await pipe.hybrid.search("laptop for programming", category="laptop", max_price=Decimal("60000"), top_k=5)
    ctx = ContextBuilder().build([h.product for h in result.items])
    products = json.loads(ctx.text)["products"]
    for item in products:
        row = pipe.repo.rows[item["product_id"]]
        assert item["price_inr"] == f"{row.price:.2f}" and item["availability"] == row.availability
    assert ctx.included_ids == [h.product.product_id for h in result.items]
    assert ctx.products["LAP-3"] is pipe.repo.rows["LAP-3"]


async def test_stage4_context_to_claude_response():
    llm = FakeLLMClient(answer=ANSWER)
    pipe = await build_pipeline(llm)
    result = await pipe.hybrid.search("laptop for programming", category="laptop", max_price=Decimal("60000"), top_k=5)
    ctx = ContextBuilder().build([h.product for h in result.items])
    from app.schemas.intent import IntentType, ShoppingIntent
    intent = ShoppingIntent(intent_type=IntentType.RECOMMENDATION, category="laptop")
    rag = await RAGService(llm).generate(message=MESSAGE, intent=intent, context=ctx)
    sent = llm.calls_for("answer_shopping_question")[0].user_content
    assert all(f'"product_id":"{pid}"' in sent for pid in ctx.included_ids)
    assert rag.output.recommended_product_ids == ["LAP-2", "LAP-3"]


async def test_stage5_response_validation_against_the_same_rows():
    llm = FakeLLMClient(answer=ANSWER)
    pipe = await build_pipeline(llm)
    result = await pipe.hybrid.search("laptop for programming", category="laptop", max_price=Decimal("60000"), top_k=5)
    ctx = ContextBuilder().build([h.product for h in result.items])
    from app.schemas.intent import IntentType, ShoppingIntent
    rag = await RAGService(llm).generate(
        message=MESSAGE, intent=ShoppingIntent(intent_type=IntentType.RECOMMENDATION), context=ctx)
    validated = ResponseValidator().validate(rag.output, ctx.products, budgets=[Decimal("60000")])
    assert validated.status == "passed" and validated.referenced_product_ids == ["LAP-3", "LAP-2"]  # retrieval order


async def test_stage6_complete_flow_through_assistant_service():
    llm = FakeLLMClient(intent=INTENT, answer=ANSWER)
    pipe = await build_pipeline(llm)
    r = await pipe.service.chat(MESSAGE, top_k=5, request_id="r1")
    assert r.validation.status == "passed" and r.grounded
    prices = {p.product_id: (p.price, p.availability.value) for p in r.products}
    assert prices == {"LAP-2": (Decimal("30000.00"), "in_stock"), "LAP-3": (Decimal("55000.00"), "out_of_stock")}
    assert len(llm.calls_for("record_shopping_intent")) == 1 and len(llm.calls_for("answer_shopping_question")) == 1

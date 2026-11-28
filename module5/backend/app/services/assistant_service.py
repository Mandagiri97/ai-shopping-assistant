"""AssistantService: the single-turn pipeline behind POST /api/v1/assistant/chat.

  message -> IntentService -> (HybridRetrievalService, only when products are needed)
          -> ContextBuilder (PostgreSQL rows) -> RAGService (Claude) -> ResponseValidator
          -> structured response

Nothing here duplicates Module 4: retrieval and database access are the existing
HybridRetrievalService / ProductService. This service owns no state and writes nothing: a failed
Claude call cannot affect PostgreSQL or the ChromaDB index (both are only read).

Degradation rules:
  * A Claude/transport failure (auth, rate limit, timeout, outage) is an error response, never
    hidden: the client gets the matching HTTP status.
  * A malformed or unverifiable MODEL ANSWER is not an error when products were retrieved: the
    answer is replaced by a deterministic one built from database fields (validation.status=fallback).
  * An unusable intent extraction falls back to a plain search on the customer's own words.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from app.core.exceptions import AppError
from app.llm.errors import (
    ContextBuildError,
    MalformedModelResponseError,
    ResponseValidationError,
    RetrievalError,
    error_category,
)
from app.llm.types import LLMUsage
from app.schemas.assistant import (
    AssistantChatResponse,
    AssistantProduct,
    ComparisonResult,
    ComparisonRow,
    SourceReference,
    ValidationReport,
)
from app.schemas.intent import ShoppingIntent
from app.services import assistant_messages as msg
from app.services.context_builder import ContextBuilder, ProductContext, clean_specifications, format_price
from app.services.hybrid_retrieval_service import HybridSearchResult, SearchHit
from app.services.intent_service import CatalogueLookup, IntentService, intent_log_fields
from app.services.rag_service import RAGService
from app.services.response_validator import ResponseValidator, ValidatedOutput

logger = logging.getLogger(__name__)

MAX_QUERY_CHARS = 500
GENERAL_MODE_NOTE = (
    "No catalogue products were retrieved for this question. Give general buying guidance only. "
    "Do not name specific products, IDs, prices, ratings or stock."
)


class Retriever(Protocol):
    async def search(self, query: str, **kwargs: Any) -> HybridSearchResult: ...


@dataclass
class _Run:
    """Per-request measurements for the final log line."""

    started: float = field(default_factory=time.perf_counter)
    retrieval_ms: float | None = None
    retrieved: int | None = None
    usages: list[LLMUsage] = field(default_factory=list)
    validation_status: str = "not_applicable"
    issue_codes: list[str] = field(default_factory=list)
    intent_type: str | None = None

    def add(self, usage: LLMUsage | None) -> None:
        if usage is not None:
            self.usages.append(usage)

    def log_fields(self) -> dict[str, Any]:
        def total(attr: str) -> int | None:
            values = [getattr(u, attr) for u in self.usages if getattr(u, attr) is not None]
            return sum(values) if values else None

        return {
            "intent_type": self.intent_type,
            "retrieval_ms": self.retrieval_ms,
            "claude_ms": round(sum(u.duration_ms for u in self.usages), 2) if self.usages else None,
            "claude_calls": len(self.usages),
            "total_ms": round((time.perf_counter() - self.started) * 1000, 2),
            "retrieved_count": self.retrieved,
            "llm_model": self.usages[-1].model if self.usages else None,
            "input_tokens": total("input_tokens"),
            "output_tokens": total("output_tokens"),
            "validation_outcome": self.validation_status,
            "validation_issues": self.issue_codes,
        }


class AssistantService:
    def __init__(
        self,
        intent: IntentService,
        retrieval: Retriever,
        rag: RAGService,
        catalogue: CatalogueLookup,
        *,
        context_builder: ContextBuilder | None = None,
        validator: ResponseValidator | None = None,
        default_top_k: int = 5,
    ) -> None:
        self._intent = intent
        self._retrieval = retrieval
        self._rag = rag
        self._catalogue = catalogue
        self._context = context_builder or ContextBuilder()
        self._validator = validator or ResponseValidator()
        self._default_top_k = default_top_k

    # ------------------------------------------------------------------ entry point

    async def chat(self, message: str, *, top_k: int | None, request_id: str) -> AssistantChatResponse:
        run = _Run()
        try:
            analysis = await self._intent.analyze(message)
            run.add(analysis.usage)
            intent = analysis.intent
            run.intent_type = intent.intent_type.value
            logger.info("intent_extracted", extra={**intent_log_fields(intent), "fallback_used": analysis.fallback_used})

            if intent.is_off_topic:
                response = await self._off_topic(intent, request_id)
            elif intent.unsupported_category:
                response = await self._unsupported_category(intent, request_id)
            elif intent.needs_retrieval:
                response = await self._answer_from_catalogue(message, intent, top_k, request_id, run)
            else:
                response = await self._general_question(message, intent, request_id, run)
        except Exception as exc:
            logger.warning(
                "assistant_request_failed",
                extra={**run.log_fields(), "error_category": error_category(exc), "validation_outcome": "error"},
            )
            raise
        logger.info("assistant_request_completed", extra=run.log_fields())
        return response

    # ------------------------------------------------------------------ deterministic paths

    async def _off_topic(self, intent: ShoppingIntent, request_id: str) -> AssistantChatResponse:
        categories = await self._catalogue.category_names()
        return self._fixed(
            msg.off_topic_answer(categories), intent, request_id, ["What product are you looking for?"]
        )

    async def _unsupported_category(self, intent: ShoppingIntent, request_id: str) -> AssistantChatResponse:
        categories = await self._catalogue.category_names()
        return self._fixed(
            msg.unsupported_category_answer(intent.unsupported_category or "that", categories),
            intent,
            request_id,
            ["Would you like to see one of our available categories?"],
        )

    @staticmethod
    def _fixed(answer: str, intent: ShoppingIntent, request_id: str, follow_ups: list[str]) -> AssistantChatResponse:
        return AssistantChatResponse(
            answer=answer,
            intent=intent,
            follow_up_questions=follow_ups,
            grounded=True,  # no product claims are made
            validation=ValidationReport(status="not_applicable"),
            request_id=request_id,
        )

    # ------------------------------------------------------------------ catalogue-backed path

    async def _answer_from_catalogue(
        self, message: str, intent: ShoppingIntent, top_k: int | None, request_id: str, run: _Run
    ) -> AssistantChatResponse:
        result = await self._retrieve(message, intent, top_k, run)
        if not result.items:
            has_filters = any(
                (intent.category, intent.brand, intent.min_budget, intent.max_budget, intent.availability)
            )
            response = self._fixed(
                msg.no_results_answer(has_filters=has_filters),
                intent,
                request_id,
                msg.no_results_follow_ups(
                    has_budget=intent.max_budget is not None or intent.min_budget is not None,
                    has_brand=intent.brand is not None,
                ),
            )
            response.warnings = list(result.warnings)
            return response

        hits = {h.product.product_id: h for h in result.items}
        context = self._build_context([h.product for h in result.items])
        try:
            rag = await self._rag.generate(message=message, intent=intent, context=context)
        except MalformedModelResponseError:
            logger.warning("rag_fallback", extra={"reason": "malformed_model_response"})
            run.validation_status, run.issue_codes = "fallback", ["malformed_model_output"]
            return self._fallback_response(intent, context, hits, request_id, ["malformed_model_output"], result.warnings)
        run.add(rag.usage)

        try:
            validated = self._validator.validate(
                rag.output, context.products, budgets=(intent.min_budget, intent.max_budget)
            )
        except Exception as exc:
            logger.exception("response_validator_crashed")
            raise ResponseValidationError() from exc
        run.validation_status = validated.status if validated.usable else "fallback"
        run.issue_codes = validated.issue_codes
        logger.info(
            "response_validated",
            extra={"validation_outcome": run.validation_status, "validation_issues": run.issue_codes},
        )
        if not validated.usable:
            return self._fallback_response(intent, context, hits, request_id, run.issue_codes, result.warnings)
        return self._validated_response(intent, validated, context, hits, request_id, result.warnings)

    async def _general_question(
        self, message: str, intent: ShoppingIntent, request_id: str, run: _Run
    ) -> AssistantChatResponse:
        """General buying advice: no retrieval. The validator runs with an EMPTY product set, so any
        product ID, price or stock claim in the reply is unsupported by definition."""
        context = self._context.build([])
        rag = await self._rag.generate(message=message, intent=intent, context=context, note=GENERAL_MODE_NOTE)
        run.add(rag.usage)
        try:
            validated = self._validator.validate(rag.output, {}, budgets=(intent.min_budget, intent.max_budget))
        except Exception as exc:
            logger.exception("response_validator_crashed")
            raise ResponseValidationError() from exc
        run.validation_status = validated.status if validated.usable else "fallback"
        run.issue_codes = validated.issue_codes
        if not validated.usable:
            return self._fixed(msg.generic_unverified_answer(), intent, request_id, []).model_copy(
                update={"validation": ValidationReport(status="fallback", issues=validated.issue_codes)}
            )
        return self._validated_response(intent, validated, context, {}, request_id, [])

    # ------------------------------------------------------------------ retrieval + context

    async def _retrieve(self, message: str, intent: ShoppingIntent, top_k: int | None, run: _Run) -> HybridSearchResult:
        wanted = top_k or self._default_top_k
        if intent.comparison_products:
            wanted = min(max(wanted, len(intent.comparison_products) + 2), 20)
        started = time.perf_counter()
        try:
            result = await self._retrieval.search(
                self._query_for(message, intent),
                category=intent.category,
                brand=intent.brand,
                min_price=intent.min_budget,
                max_price=intent.max_budget,
                availability=intent.availability.value if intent.availability else None,
                top_k=wanted,
            )
        except AppError:
            raise  # already a clean, client-safe error (400/503 ...)
        except Exception as exc:
            logger.exception("retrieval_failed")
            raise RetrievalError() from exc
        run.retrieval_ms = round((time.perf_counter() - started) * 1000, 2)
        run.retrieved = len(result.items)
        logger.info("retrieval_completed", extra={"retrieval_ms": run.retrieval_ms, "retrieved_count": run.retrieved})
        return result

    @staticmethod
    def _query_for(message: str, intent: ShoppingIntent) -> str:
        if intent.comparison_products:
            base = " ".join(intent.comparison_products)
        else:
            base = intent.search_text or message
        extras = [f for f in intent.required_features if f.casefold() not in base.casefold()]
        return " ".join([base, *extras]).strip()[:MAX_QUERY_CHARS]

    def _build_context(self, rows: list[Any]) -> ProductContext:
        try:
            return self._context.build(rows)
        except ContextBuildError:
            raise
        except Exception as exc:
            logger.exception("context_build_failed")
            raise ContextBuildError() from exc

    # ------------------------------------------------------------------ response assembly

    def _validated_response(
        self,
        intent: ShoppingIntent,
        validated: ValidatedOutput,
        context: ProductContext,
        hits: dict[str, SearchHit],
        request_id: str,
        warnings: list[str],
    ) -> AssistantChatResponse:
        comparison = None
        if validated.comparison is not None:
            comparison = ComparisonResult(
                product_ids=validated.comparison.product_ids,
                summary=validated.comparison.summary,
                rows=[ComparisonRow(attribute=a, values=v) for a, v in validated.comparison.rows],
            )
        return AssistantChatResponse(
            answer=validated.answer,
            intent=intent,
            products=[self._product_view(context.products[pid], hits.get(pid)) for pid in validated.referenced_product_ids],
            comparison=comparison,
            follow_up_questions=validated.follow_up_questions,
            general_advice=validated.general_advice,
            sources=self._sources(context, hits),
            grounded=True,
            validation=ValidationReport(status=validated.status, issues=validated.issue_codes),
            warnings=list(warnings),
            request_id=request_id,
        )

    def _fallback_response(
        self,
        intent: ShoppingIntent,
        context: ProductContext,
        hits: dict[str, SearchHit],
        request_id: str,
        issue_codes: list[str],
        warnings: list[str],
    ) -> AssistantChatResponse:
        rows = [context.products[pid] for pid in context.included_ids][: msg.MAX_FALLBACK_PRODUCTS]
        return AssistantChatResponse(
            answer=msg.fallback_answer(rows),
            intent=intent,
            products=[self._product_view(r, hits.get(r.product_id)) for r in rows],
            sources=self._sources(context, hits),
            grounded=True,  # built only from database fields
            validation=ValidationReport(status="fallback", issues=sorted(set(issue_codes))),
            warnings=list(warnings),
            request_id=request_id,
        )

    @staticmethod
    def _product_view(row: Any, hit: SearchHit | None) -> AssistantProduct:
        rating = getattr(row, "rating", None)
        return AssistantProduct(
            product_id=row.product_id,
            name=row.name,
            brand=row.brand,
            category=row.category,
            price=Decimal(format_price(row.price)),
            availability=getattr(row.availability, "value", row.availability),
            rating=Decimal(str(rating)) if rating is not None else None,
            specifications=clean_specifications(getattr(row, "specifications", None)),
            relevance_score=hit.similarity if hit else None,
            rank=hit.rank if hit else None,
        )

    @staticmethod
    def _sources(context: ProductContext, hits: dict[str, SearchHit]) -> list[SourceReference]:
        return [
            SourceReference(
                product_id=pid,
                name=context.products[pid].name,
                relevance_score=hits[pid].similarity if pid in hits else None,
                rank=hits[pid].rank if pid in hits else None,
            )
            for pid in context.included_ids
        ]

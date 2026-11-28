"""Request/response schemas for POST /api/v1/assistant/chat (Module 5). Additive: nothing existing changes."""
from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.intent import ShoppingIntent
from app.schemas.product import Availability

MAX_MESSAGE_CHARS = 1000
MAX_ASSISTANT_TOP_K = 20

Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_MESSAGE_CHARS)]


class AssistantChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Message = Field(description="What the customer is asking, in natural language")
    top_k: int | None = Field(
        default=None, ge=1, le=MAX_ASSISTANT_TOP_K, description="Products to retrieve (default ASSISTANT_DEFAULT_TOP_K)"
    )


class AssistantProduct(BaseModel):
    """A product the answer refers to. Every value comes from PostgreSQL, never from the model."""

    product_id: str
    name: str
    brand: str
    category: str
    price: Decimal = Field(description="INR, from PostgreSQL")
    availability: Availability
    rating: Decimal | None = None
    specifications: dict[str, Any] = Field(default_factory=dict)
    relevance_score: float | None = Field(default=None, description="Cosine similarity reported by ChromaDB")
    rank: int | None = None


class ComparisonRow(BaseModel):
    attribute: str
    values: dict[str, str] = Field(description="product_id -> value (each cell verified against PostgreSQL)")


class ComparisonResult(BaseModel):
    product_ids: list[str]
    summary: str = ""
    rows: list[ComparisonRow] = Field(default_factory=list)


class SourceReference(BaseModel):
    product_id: str
    name: str
    data_source: Literal["postgresql"] = "postgresql"
    retrieval_source: Literal["chromadb"] = "chromadb"
    relevance_score: float | None = None
    rank: int | None = None


class ValidationReport(BaseModel):
    status: Literal["passed", "repaired", "fallback", "not_applicable"] = Field(
        description="passed: nothing to fix. repaired: unsupported sentences/cells were removed. "
        "fallback: the answer was replaced by a deterministic one built from database fields. "
        "not_applicable: a fixed message with no model text."
    )
    issues: list[str] = Field(default_factory=list, description="Issue codes found (never customer text)")


class AssistantChatResponse(BaseModel):
    answer: str
    intent: ShoppingIntent
    products: list[AssistantProduct] = Field(default_factory=list)
    comparison: ComparisonResult | None = None
    follow_up_questions: list[str] = Field(default_factory=list)
    general_advice: str | None = Field(default=None, description="Unverified general guidance, kept apart from catalogue facts")
    sources: list[SourceReference] = Field(default_factory=list)
    grounded: bool = Field(
        description="True when every product fact in answer/products/comparison was verified against PostgreSQL "
        "(or the response makes no product claims). general_advice is excluded: it is general guidance."
    )
    validation: ValidationReport
    warnings: list[str] = Field(default_factory=list)
    request_id: str

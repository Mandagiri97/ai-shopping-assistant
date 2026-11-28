"""Structured shopping intent (Module 5). Validates what the language model extracted."""
from __future__ import annotations

from decimal import Decimal
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.schemas.product import Availability

Phrase = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
MAX_LIST_ITEMS = 10
MAX_SEARCH_TEXT = 500  # same limit as the retrieval query


class IntentType(str, Enum):
    PRODUCT_SEARCH = "product_search"
    RECOMMENDATION = "recommendation"
    PRODUCT_COMPARISON = "product_comparison"
    PRODUCT_QUESTION = "product_question"
    GENERAL_SHOPPING_QUESTION = "general_shopping_question"
    OFF_TOPIC = "off_topic"


class ShoppingIntent(BaseModel):
    """What the customer asked for. Unstated things stay null/empty: nothing is invented."""

    model_config = ConfigDict(extra="ignore")

    intent_type: IntentType
    category: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=64)] | None = None
    brand: Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)] | None = None
    min_budget: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)  # INR, inclusive
    max_budget: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)  # INR, inclusive
    required_features: list[Phrase] = Field(default_factory=list)
    excluded_features: list[Phrase] = Field(default_factory=list)
    availability: Availability | None = None  # only when the customer explicitly asked for it
    comparison_products: list[Phrase] = Field(default_factory=list)
    asks_specification: bool = False
    asks_recommendation: bool = False
    unrelated_to_shopping: bool = False
    search_text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_SEARCH_TEXT)] | None = None
    ambiguities: list[Phrase] = Field(default_factory=list)  # what the request leaves unclear

    # Set by IntentService after checking the catalogue, never by the model:
    unsupported_category: str | None = None  # a product type the store does not sell
    unsupported_brand: str | None = None  # a brand the store does not carry

    @field_validator("required_features", "excluded_features", "comparison_products", "ambiguities")
    @classmethod
    def _clean_list(cls, items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in items:
            key = item.casefold()
            if key not in seen:
                seen.add(key)
                out.append(item)
        if len(out) > MAX_LIST_ITEMS:
            out = out[:MAX_LIST_ITEMS]
        return out

    @field_validator("category", "brand", "search_text")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value or None

    @model_validator(mode="after")
    def _consistent(self) -> "ShoppingIntent":
        if self.min_budget is not None and self.max_budget is not None and self.min_budget > self.max_budget:
            raise ValueError("min_budget cannot be greater than max_budget")
        if self.unrelated_to_shopping != (self.intent_type == IntentType.OFF_TOPIC):
            raise ValueError("unrelated_to_shopping must match intent_type == off_topic")
        return self

    @property
    def is_off_topic(self) -> bool:
        return self.intent_type == IntentType.OFF_TOPIC

    @property
    def needs_retrieval(self) -> bool:
        return self.intent_type in {
            IntentType.PRODUCT_SEARCH,
            IntentType.RECOMMENDATION,
            IntentType.PRODUCT_COMPARISON,
            IntentType.PRODUCT_QUESTION,
        }

"""What the model must return (the forced tool call of RAGService). Validated before use."""
from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True)]


class ComparisonRowOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    attribute: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    values: dict[str, Annotated[str, StringConstraints(max_length=200)]] = Field(default_factory=dict, max_length=6)


class ComparisonOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    product_ids: list[str] = Field(default_factory=list, max_length=6)
    summary: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    rows: list[ComparisonRowOutput] = Field(default_factory=list, max_length=15)


class RagModelOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    recommended_product_ids: list[str] = Field(default_factory=list, max_length=10)
    comparison: ComparisonOutput | None = None
    follow_up_questions: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]] = Field(
        default_factory=list, max_length=3
    )
    missing_information: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]] = Field(
        default_factory=list, max_length=5
    )
    general_advice: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)] | None = None

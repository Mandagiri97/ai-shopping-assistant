"""Request and response schemas for POST /api/v1/search (Module 4). Additive: no existing schema changes."""
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.product import Availability, Brand, Category, ProductRead
from app.services.hybrid_retrieval_service import MAX_TOP_K
from app.services.semantic_retrieval_service import MAX_QUERY_LENGTH

Query = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUERY_LENGTH)]

RETRIEVAL_METHOD = "semantic_chromadb+postgresql_filters"


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    query: Query = Field(description="Natural-language description of what the customer wants")
    category: Category | None = None
    brand: Brand | None = Field(default=None, description="Case-insensitive")
    min_price: Decimal | None = Field(default=None, ge=0, description="Inclusive, in INR")
    max_price: Decimal | None = Field(default=None, ge=0, description="Inclusive, in INR")
    availability: Availability | None = None
    top_k: int | None = Field(default=None, ge=1, le=MAX_TOP_K, description="Defaults to RETRIEVAL_TOP_K")

    @model_validator(mode="after")
    def _price_range(self) -> "SearchRequest":
        if self.min_price is not None and self.max_price is not None and self.min_price > self.max_price:
            raise ValueError("min_price cannot be greater than max_price")
        return self


class SearchResultItem(BaseModel):
    product_id: str
    rank: int = Field(description="1 = most relevant, after filtering")
    relevance_score: float = Field(description="Cosine similarity reported by ChromaDB, in [-1, 1]")
    retrieval_source: Literal["chromadb"] = "chromadb"
    product: ProductRead = Field(description="Current record from PostgreSQL (the source of truth)")


class SearchResponse(BaseModel):
    query: str
    items: list[SearchResultItem]
    total: int = Field(description="Number of results returned (at most top_k)")
    top_k: int
    candidates_considered: int = Field(description="Semantic candidates examined before filtering")
    retrieval_method: str = RETRIEVAL_METHOD
    warnings: list[str] = Field(default_factory=list)

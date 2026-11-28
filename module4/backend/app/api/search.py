"""POST /api/v1/search. Thin on purpose: validate, call HybridRetrievalService, shape the response."""
from fastapi import APIRouter

from app.api.retrieval_dependencies import HybridServiceDep
from app.schemas.product import ProductRead
from app.schemas.search import SearchRequest, SearchResponse, SearchResultItem

router = APIRouter(prefix="/api/v1/search", tags=["search"])


@router.post("", response_model=SearchResponse, summary="Hybrid semantic + structured product search")
async def search_products(body: SearchRequest, service: HybridServiceDep) -> SearchResponse:
    result = await service.search(
        body.query,
        category=body.category,
        brand=body.brand,
        min_price=body.min_price,
        max_price=body.max_price,
        availability=body.availability,
        top_k=body.top_k,
    )
    return SearchResponse(
        query=body.query,
        items=[
            SearchResultItem(
                product_id=hit.product.product_id,
                rank=hit.rank,
                relevance_score=hit.similarity,
                product=ProductRead.model_validate(hit.product),
            )
            for hit in result.items
        ],
        total=result.total,
        top_k=result.top_k,
        candidates_considered=result.candidates_considered,
        warnings=result.warnings,
    )

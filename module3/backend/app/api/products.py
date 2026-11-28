"""Read-only product endpoints. Thin on purpose: validation in, ProductService call, schema out."""
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import ProductServiceDep
from app.repositories.product_repository import MAX_PAGE_SIZE
from app.schemas.product import Availability, ProductRead
from app.schemas.product_list import ProductListResponse

router = APIRouter(prefix="/api/v1/products", tags=["products"])


@router.get("", response_model=ProductListResponse, summary="List and filter products")
async def list_products(
    service: ProductServiceDep,
    category: Annotated[str | None, Query(min_length=1, max_length=64, description="e.g. laptop")] = None,
    brand: Annotated[str | None, Query(min_length=1, max_length=64, description="Case-insensitive")] = None,
    availability: Annotated[Availability | None, Query()] = None,
    min_price: Annotated[Decimal | None, Query(ge=0, description="Inclusive, in INR")] = None,
    max_price: Annotated[Decimal | None, Query(ge=0, description="Inclusive, in INR")] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProductListResponse:
    page = await service.list_products(
        category=category,
        brand=brand,
        availability=availability,
        min_price=min_price,
        max_price=max_price,
        limit=limit,
        offset=offset,
    )
    return ProductListResponse(
        items=[ProductRead.model_validate(p) for p in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/{product_id}", response_model=ProductRead, summary="Get one product")
async def get_product(product_id: str, service: ProductServiceDep) -> ProductRead:
    return ProductRead.model_validate(await service.get_product(product_id))

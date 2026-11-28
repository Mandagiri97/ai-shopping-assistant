"""Response schema for the paginated product listing (Module 3). Additive: product.py is untouched."""
from pydantic import BaseModel, Field

from app.schemas.product import ProductRead


class ProductListResponse(BaseModel):
    items: list[ProductRead]
    total: int = Field(description="Products matching the filters, ignoring paging")
    limit: int
    offset: int

from app.models.base import Base
from app.models.product import Product

# Importing every model here registers it on Base.metadata (Alembic relies on this).
__all__ = ["Base", "Product"]

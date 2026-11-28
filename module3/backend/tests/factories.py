from decimal import Decimal

from app.schemas.product import ProductCreate


def product_data(**overrides) -> dict:
    data = {
        "product_id": "LAP-0001",
        "name": "AeroBook 14",
        "description": "Thin and light laptop for students and developers with all-day battery.",
        "category": "laptop",
        "brand": "Aero",
        "price": Decimal("54990.00"),
        "specifications": {
            "ram_gb": 16,
            "storage_gb": 512,
            "cpu": "Ryzen 5 7530U",
            "battery_hours": 10,
            "weight_kg": 1.3,
            "ports": ["USB-C", "HDMI", "USB-A"],
        },
        "features": ["backlit keyboard", "fingerprint reader"],
        "rating": Decimal("4.35"),
        "rating_count": 120,
        "availability": "in_stock",
    }
    data.update(overrides)
    return data


def make_product(**overrides) -> ProductCreate:
    return ProductCreate(**product_data(**overrides))

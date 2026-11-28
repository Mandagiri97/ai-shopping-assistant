"""Product rows with realistic IDs, specs and ratings for Module 5 unit tests."""
from decimal import Decimal
from types import SimpleNamespace


def row(pid, name, brand, price, availability="in_stock", *, specs=None, rating=None, features=(),
        description="A laptop.", category="laptop"):
    return SimpleNamespace(
        product_id=pid, name=name, brand=brand, category=category, price=Decimal(price), availability=availability,
        specifications=specs or {}, features=list(features),
        rating=None if rating is None else Decimal(rating), rating_count=10 if rating else 0, description=description,
    )


AIR = row("LAP-0001", "Air 14", "Zentrik", "54990.00", "in_stock",
          specs={"ram_gb": 16, "storage_gb": 1024, "battery_hours": 11, "cpu": "Ryzen 7"}, rating="4.35",
          features=["backlit keyboard"], description="Air 14 is a thin laptop with 16GB RAM.")
PRO = row("LAP-0002", "Air 14 Pro", "Zentrik", "74990.00", "out_of_stock", specs={"ram_gb": 32, "storage_gb": 512}, rating="4.60")
TITAN = row("LAP-0003", "Titan", "Forge", "89990.00", "discontinued", specs={"ram_gb": 16})


def catalogue():
    return {r.product_id: r for r in (AIR, PRO, TITAN)}

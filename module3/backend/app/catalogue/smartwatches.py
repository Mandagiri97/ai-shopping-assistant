"""25 synthetic smartwatches and fitness bands."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.catalogue._common import IN_STOCK, SMARTWATCH, Record, make_record

_PHRASE = {
    "band": "an affordable fitness band",
    "fitness": "a fitness-focused smartwatch",
    "smart": "a full-featured smartwatch",
    "outdoor": "a rugged outdoor smartwatch",
    "premium": "a premium smartwatch",
}
_BASE_FEATURES = {
    "band": ["Step and sleep tracking", "Multiple sport modes", "Notification alerts"],
    "fitness": ["Step and sleep tracking", "Multiple sport modes", "Notification alerts"],
    "smart": ["Bluetooth calling", "Notification alerts", "Multiple sport modes", "Music control"],
    "outdoor": ["Multi-band GPS", "Compass and barometer", "Multiple sport modes", "Route navigation"],
    "premium": ["Bluetooth calling", "Always-on AMOLED display", "Sapphire glass", "Music control"],
}


@dataclass(frozen=True)
class WatchRow:
    brand: str
    name: str
    segment: str
    price: int
    display: float
    battery_days: int
    gps: bool
    spo2: bool
    water_atm: int
    strap: str
    rating: float | None
    count: int
    availability: str = IN_STOCK
    os: str = "Android and iOS"
    drop: tuple[str, ...] = field(default_factory=tuple)


def _r(brand, name, seg, price, disp, days, gps, spo2, atm, strap, rating, count, availability=IN_STOCK, os="Android and iOS", drop=()):
    return WatchRow(brand, name, seg, price, disp, days, gps, spo2, atm, strap, rating, count,
                    availability, os, tuple(drop))  # fmt: skip


ROWS: tuple[WatchRow, ...] = (
    _r("Tempo", "Tempo Band 1", "band", 1999, 1.1, 12, False, False, 3, "silicone", 3.8, 5200),
    _r("Kinetix", "Kinetix Fit 2", "band", 2499, 1.47, 10, False, True, 3, "silicone", 3.9, 3100),  # price pair
    _r("Strida", "Strida Go", "fitness", 2999, 1.69, 7, False, True, 3, "silicone", 3.9, 2200),  # price pair
    _r("Vitalis", "Vital Lite", "fitness", 2999, 1.8, 6, False, True, 3, "silicone", 4.0, 1750),  # price pair
    _r("Orbix", "Orbix Pulse", "fitness", 3999, 1.83, 8, False, True, 5, "silicone", 4.1, 1330, drop=("battery_days",)),
    _r("Tempo", "Tempo Fit 3", "fitness", 4999, 1.78, 7, True, True, 5, "silicone", 4.1, 905),
    _r("Kinetix", "Kinetix Fit 2 Pro", "fitness", 5999, 1.85, 7, True, True, 5, "silicone", 4.2, 640),
    _r("Strida", "Strida Call", "smart", 6999, 1.85, 5, False, True, 3, "silicone", 4.0, 780),
    _r("Vitalis", "Vital Active", "fitness", 7999, 1.9, 9, True, True, 5, "silicone", 4.2, 540),
    _r("Orbix", "Orbix Calling", "smart", 8999, 1.96, 4, False, True, 3, "silicone", 4.1, 510),
    _r("Tempo", "Tempo Smart 4", "smart", 9999, 1.96, 5, True, True, 5, "silicone", 4.2, 460),  # 10k boundary
    _r("Strida", "Strida Smart", "smart", 10000, 1.96, 5, True, True, 5, "stainless steel", 4.3, 390),  # 10k boundary
    _r("Vitalis", "Vital Smart 2", "smart", 10001, 2.01, 4, True, True, 5, "leather", None, 0),  # 10k boundary, unrated
    _r("Kinetix", "Kinetix Sport", "fitness", 11999, 1.9, 10, True, True, 5, "silicone", 4.3, 320),
    _r("Orbix", "Orbix Smart Pro", "smart", 12999, 2.0, 5, True, True, 5, "stainless steel", 4.3, 270,
       availability="out_of_stock"),  # out of stock
    _r("Tempo", "Tempo Smart 4 Plus", "smart", 14999, 2.01, 6, True, True, 5, "stainless steel", 4.4, 240),
    _r("Strida", "Strida Outdoor", "outdoor", 16999, 1.5, 14, True, True, 10, "silicone", 4.4, 190),
    _r("Vitalis", "Vital Pro", "smart", 19999, 1.96, 6, True, True, 5, "leather", 4.4, 160),  # price pair
    _r("Kinetix", "Kinetix Trek", "outdoor", 19999, 1.5, 16, True, True, 10, "silicone", 4.5, 130),  # price pair
    _r("Orbix", "Orbix Elite", "premium", 24999, 1.9, 5, True, True, 5, "stainless steel", 4.5, 105),
    _r("Tempo", "Tempo Titan", "outdoor", 29999, 1.5, 18, True, True, 10, "titanium", 4.6, 88,
       availability="out_of_stock"),  # out of stock
    _r("Strida", "Strida Elite LTE", "premium", 34999, 1.96, 4, True, True, 5, "stainless steel", 4.5, 74),
    _r("Vitalis", "Vital Ultra", "premium", 39999, 1.95, 5, True, True, 10, "titanium", 4.8, 4),  # 4.8 from 4 reviews
    _r("Kinetix", "Kinetix Fit 2 (2022)", "band", 2499, 1.47, 8, False, False, 3, "silicone", 3.8, 4800,
       availability="discontinued"),  # discontinued, similar name + same price as Kinetix Fit 2
    _r("Orbix", "Orbix Titan", "premium", 44999, 1.92, 6, True, True, 10, "titanium", None, 0),  # unrated
)


def _specs(row: WatchRow) -> dict[str, Any]:
    specs: dict[str, Any] = {
        "display_inches": row.display,
        "battery_days": row.battery_days,
        "gps": row.gps,
        "heart_rate_monitor": True,
        "spo2": row.spo2,
        "water_resistance_atm": row.water_atm,
        "compatible_os": row.os,
        "strap_material": row.strap,
    }
    for key in row.drop:
        del specs[key]
    return specs


def _description(row: WatchRow, specs: dict[str, Any]) -> str:
    parts = [f"The {row.name} is {_PHRASE[row.segment]} with a {row.display}-inch display."]
    tracking = "heart-rate monitoring"
    if row.spo2:
        tracking += ", blood-oxygen (SpO2) tracking"
    parts.append(f"It offers {tracking}{' and built-in GPS' if row.gps else ''}.")
    if "battery_days" in specs:
        parts.append(f"Battery lasts up to {specs['battery_days']} days on a charge.")
    parts.append(f"Water resistance is rated at {row.water_atm} ATM, with a {row.strap} strap.")
    return " ".join(parts)


def _features(row: WatchRow, specs: dict[str, Any]) -> list[str]:
    feats = list(_BASE_FEATURES[row.segment])
    if row.gps and "Multi-band GPS" not in feats:
        feats.append("Built-in GPS")
    if row.price >= 29999:
        feats.append("eSIM / LTE support" if row.segment == "premium" else "Extended battery mode")
    return feats[:6]


def build_smartwatches() -> list[Record]:
    records: list[Record] = []
    for index, row in enumerate(ROWS):
        specs = _specs(row)
        records.append(
            make_record(
                product_id=f"WCH-{index + 1:04d}",
                name=row.name,
                brand=row.brand,
                category=SMARTWATCH,
                description=_description(row, specs),
                price=row.price,
                specifications=specs,
                features=_features(row, specs),
                rating=row.rating,
                rating_count=row.count,
                availability=row.availability,
            )
        )
    return records

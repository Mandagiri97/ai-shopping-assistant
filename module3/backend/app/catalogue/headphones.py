"""25 synthetic headphones (over-ear, on-ear, in-ear and neckband; wired and wireless)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.catalogue._common import HEADPHONES, IN_STOCK, Record, make_record

_WIRELESS = "Bluetooth"
_BOTH = "Bluetooth + Wired"
_WIRED = "Wired"
_PHRASE = {
    "over-ear": "over-ear",
    "on-ear": "on-ear",
    "in-ear": "true wireless in-ear",
    "neckband": "neckband-style wireless",
}


@dataclass(frozen=True)
class HeadphoneRow:
    brand: str
    name: str
    kind: str  # over-ear | on-ear | in-ear | neckband
    price: int
    connectivity: str
    anc: bool
    battery: int | None  # None for wired models: battery life does not apply
    driver_mm: float
    bluetooth: str | None
    water: str | None
    rating: float | None
    count: int
    availability: str = IN_STOCK


def _r(brand, name, kind, price, conn, anc, battery, driver, bt, water, rating, count, availability=IN_STOCK):
    return HeadphoneRow(brand, name, kind, price, conn, anc, battery, driver, bt, water,
                        rating, count, availability)  # fmt: skip


ROWS: tuple[HeadphoneRow, ...] = (
    _r("Bassline", "Bass Wire 1", "in-ear", 799, _WIRED, False, None, 10, None, None, 3.8, 3400),  # wired
    _r("Tonix", "Tonix Neck 2", "neckband", 1299, _WIRELESS, False, 30, 9.2, "5.0", "IPX4", 3.9, 2650),  # price pair
    _r("Bassline", "Bass Buds 1", "in-ear", 1499, _WIRELESS, False, 20, 10, "5.3", "IPX4", 3.9, 1980),
    _r("Auralis", "Aura Neck Pro", "neckband", 2499, _WIRELESS, True, 35, 10, "5.3", "IPX5", 4.1, 870),
    _r("Clearwave", "Clear Buds Go", "in-ear", 2999, _WIRELESS, False, 24, 10, "5.3", "IPX4", 4.0, 1420),  # price pair
    _r("Sonique", "Sonic On 1", "on-ear", 2999, _WIRELESS, False, 40, 40, "5.2", None, 4.1, 760),  # price pair
    _r("Tonix", "Tonix Buds Air", "in-ear", 3499, _WIRELESS, True, 28, 11, "5.3", "IPX5", 4.1, 930),
    _r("Auralis", "Aura Over 1", "over-ear", 3999, _WIRELESS, False, 50, 40, "5.3", None, 4.2, 1210),
    _r("Bassline", "Bass Over Pro", "over-ear", 4499, _WIRELESS, True, 40, 40, "5.3", None, 4.2, 640),
    _r("Clearwave", "Clear Buds Lite", "in-ear", 4999, _WIRELESS, True, 30, 10, "5.3", "IPX4", 4.1, 1105),  # 5k boundary
    _r("Sonique", "Sonic Buds 2", "in-ear", 5000, _WIRELESS, True, 32, 11, "5.3", "IPX5", 4.2, 802),  # 5k boundary
    _r("Auralis", "Aura Buds Pro", "in-ear", 5001, _WIRELESS, True, 36, 11, "5.3", "IPX4", 4.3, 417),  # 5k boundary
    _r("Tonix", "Tonix Studio W", "over-ear", 5999, _WIRED, False, None, 50, None, None, 4.4, 360),  # wired
    _r("Sonique", "Sonic Over 2", "over-ear", 6999, _WIRELESS, True, 45, 40, "5.3", None, 4.3, 588,
       availability="out_of_stock"),  # out of stock
    _r("Clearwave", "Clear Over ANC", "over-ear", 7999, _WIRELESS, True, 55, 40, "5.3", None, 4.4, 472),  # price pair
    _r("Bassline", "Bass Buds Pro", "in-ear", 7999, _WIRELESS, True, 38, 11, "5.3", "IPX5", 4.3, 395),  # price pair
    _r("Auralis", "Aura Over Pro", "over-ear", 9999, _BOTH, True, 60, 40, "5.3", None, 4.4, 301),
    _r("Tonix", "Tonix Studio BT", "over-ear", 12999, _BOTH, True, 50, 45, "5.3", None, 4.5, 214),
    _r("Sonique", "Sonic Over 3", "over-ear", 14999, _WIRELESS, True, 40, 40, "5.3", None, 4.9, 3),  # 4.9 from 3 reviews
    _r("Clearwave", "Clear Over Max", "over-ear", 19999, _WIRELESS, True, 50, 50, "5.3", None, 4.6, 156),  # price pair
    _r("Auralis", "Aura Buds Max", "in-ear", 19999, _WIRELESS, True, 36, 11, "5.3", "IPX4", None, 0),  # unrated, price pair
    _r("Sonique", "Sonic Over Elite", "over-ear", 24999, _WIRELESS, True, 50, 50, "5.4", None, 4.6, 98,
       availability="out_of_stock"),  # out of stock
    _r("Bassline", "Bass Over Elite", "over-ear", 29999, _WIRELESS, True, 45, 50, "5.4", None, 4.7, 71),
    _r("Clearwave", "Clear Studio Pro", "over-ear", 34999, _BOTH, True, 60, 50, "5.4", None, None, 0),  # unrated
    _r("Tonix", "Tonix Neck 2 (2022)", "neckband", 1299, _WIRELESS, False, 25, 9.2, "5.0", "IPX4", 3.8, 4100,
       availability="discontinued"),  # discontinued, similar name + same price as Tonix Neck 2
)


def _specs(row: HeadphoneRow) -> dict[str, Any]:
    specs: dict[str, Any] = {
        "type": row.kind,
        "connectivity": row.connectivity,
        "noise_cancelling": row.anc,
        "driver_mm": row.driver_mm,
    }
    if row.battery is not None:
        specs["battery_hours"] = row.battery
    if row.bluetooth is not None:
        specs["bluetooth_version"] = row.bluetooth
    if row.water is not None:
        specs["water_resistance"] = row.water
    return specs


def _description(row: HeadphoneRow, specs: dict[str, Any]) -> str:
    phrase = "wired in-ear" if (row.kind == "in-ear" and row.connectivity == _WIRED) else _PHRASE[row.kind]
    parts = [f"The {row.name} are {phrase} headphones with {row.driver_mm:g}mm drivers and {row.connectivity.lower()} connectivity."]
    parts.append(
        "Active noise cancellation reduces background noise on commutes and in busy offices."
        if row.anc
        else "A natural, balanced sound signature suits music, podcasts and calls."
    )
    if "battery_hours" in specs:
        parts.append(f"Battery life is rated at up to {specs['battery_hours']} hours.")
    if "water_resistance" in specs:
        parts.append(f"{specs['water_resistance']} water resistance makes them suitable for workouts.")
    return " ".join(parts)


def _features(row: HeadphoneRow, specs: dict[str, Any]) -> list[str]:
    feats: list[str] = []
    if row.anc:
        feats.append("Active noise cancellation")
    feats.append("Built-in microphone")
    if row.kind in ("over-ear", "on-ear"):
        feats.append("Foldable design" if row.connectivity != _WIRED else "Detachable cable")
    if row.kind == "in-ear" and row.connectivity != _WIRED:
        feats += ["Touch controls", "Charging case"]
    if row.kind == "neckband":
        feats.append("Magnetic earbuds")
    if row.bluetooth in ("5.3", "5.4") and row.price > 5000:
        feats.append("Multipoint pairing")
    if "water_resistance" in specs:
        feats.append(f"{specs['water_resistance']} sweat and splash resistance")
    return feats[:6]


def build_headphones() -> list[Record]:
    records: list[Record] = []
    for index, row in enumerate(ROWS):
        specs = _specs(row)
        records.append(
            make_record(
                product_id=f"HDP-{index + 1:04d}",
                name=row.name,
                brand=row.brand,
                category=HEADPHONES,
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

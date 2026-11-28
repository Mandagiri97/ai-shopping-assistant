"""60 synthetic laptops. Brands and models are fictional; CPUs and GPUs use real part names."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.catalogue._common import IN_STOCK, LAPTOP, Record, make_record, pick, storage_label

# key -> (name, cores)
CPUS: dict[str, tuple[str, int]] = {
    "c3": ("Intel Celeron N4500", 2),
    "p6": ("Intel Pentium N6000", 4),
    "i3": ("Intel Core i3-1315U", 6),
    "i5u": ("Intel Core i5-1335U", 10),
    "i7u": ("Intel Core i7-1355U", 10),
    "i5h": ("Intel Core i5-13420H", 8),
    "i7h": ("Intel Core i7-13700H", 14),
    "u5": ("Intel Core Ultra 5 125U", 12),
    "u7": ("Intel Core Ultra 7 155H", 16),
    "r3": ("AMD Ryzen 3 7320U", 4),
    "r5": ("AMD Ryzen 5 7530U", 6),
    "r7": ("AMD Ryzen 7 7735HS", 8),
    "r9": ("AMD Ryzen 9 7940HS", 8),
    "sx": ("Qualcomm Snapdragon X Plus", 10),
}
GPUS: dict[str, str] = {
    "igpu": "Integrated",
    "g1650": "NVIDIA GeForce GTX 1650 4GB",
    "r3050": "NVIDIA GeForce RTX 3050 4GB",
    "r4050": "NVIDIA GeForce RTX 4050 6GB",
    "r4060": "NVIDIA GeForce RTX 4060 8GB",
    "r4070": "NVIDIA GeForce RTX 4070 8GB",
}
_SIZES = {11: 11.6, 13: 13.3, 14: 14.0, 15: 15.6, 16: 16.0}
_BASE_WEIGHT = {11.6: 1.2, 13.3: 1.1, 14.0: 1.4, 15.6: 1.7, 16.0: 1.9}
_WEIGHT_ADJUST = {"budget": 0.1, "student": 0.0, "everyday": 0.0, "business": -0.1,
                  "creator": 0.1, "gaming": 0.4, "ultraportable": -0.25}  # fmt: skip

_PHRASE = {
    "budget": "an affordable",
    "student": "a lightweight, student-friendly",
    "everyday": "a versatile everyday",
    "business": "a professional business-class",
    "creator": "a creator-focused",
    "gaming": "a high-performance gaming",
    "ultraportable": "an ultra-portable premium",
}
_TAGLINES = {
    "budget": ("A sensible pick for browsing, documents and video calls on a tight budget.",
               "Covers everyday web, office and streaming needs without stretching the budget."),
    "student": ("Light enough for the daily commute and capable for classes, notes and research.",
                "A dependable companion for lectures, assignments and online study."),
    "everyday": ("Balanced performance for work from home, multitasking and entertainment.",
                 "Handles office work, streaming and light photo editing with ease."),
    "business": ("Built for meetings, travel and long workdays, with a sturdy, professional feel.",
                 "Suited to office productivity, video conferencing and secure business use."),
    "creator": ("Strong performance and a sharp display for photo, video and design work.",
                "Designed for editing, rendering and creative software."),
    "gaming": ("Sustained performance and fast refresh rates for modern games.",
               "Cooling and graphics power aimed at demanding games and esports."),
    "ultraportable": ("Very light and thin, with a high-resolution display for work on the move.",
                      "A premium travel laptop that is easy to carry all day."),
}
_BASE_FEATURES = {
    "budget": ["HD webcam", "Lightweight body"],
    "student": ["Lightweight design", "Backlit keyboard", "HD webcam"],
    "everyday": ["Backlit keyboard", "Fast SSD storage", "Fingerprint reader"],
    "business": ["Fingerprint reader", "Backlit keyboard", "Privacy shutter webcam", "TPM security chip"],
    "creator": ["Colour-accurate display", "Backlit keyboard", "Thunderbolt/USB4 port"],
    "gaming": ["RGB backlit keyboard", "Advanced cooling system", "High refresh rate display"],
    "ultraportable": ["Aluminium chassis", "Backlit keyboard", "Fast charging", "Thunderbolt/USB4 port"],
}


@dataclass(frozen=True)
class LaptopRow:
    brand: str
    name: str
    segment: str
    price: int
    ram: int
    storage: int
    cpu: str
    gpu: str
    battery: int | None  # None = battery_hours deliberately missing (edge case)
    availability: str = IN_STOCK
    rating: float | None = None
    count: int = 0
    over: dict[str, Any] = field(default_factory=dict)  # per-row overrides (display, res, os, ...)


def _r(brand, name, seg, price, ram, storage, cpu, gpu, battery, rating, count, availability=IN_STOCK, **over):
    return LaptopRow(brand, name, seg, price, ram, storage, cpu, gpu, battery,
                     availability, rating, count, dict(over))  # fmt: skip


# Edge cases are marked inline. Order defines the ID: row 1 -> LAP-0001.
ROWS: tuple[LaptopRow, ...] = (
    _r("Aerion", "Aero Lite 14", "student", 24990, 8, 256, "r3", "igpu", 8, 3.9, 640),
    _r("Voltix", "Volt Go 15", "budget", 27490, 8, 256, "p6", "igpu", 6, 3.7, 1520),
    _r("Kestrel", "Kestrel S11", "budget", 29990, 8, 128, "c3", "igpu", 12, 4.0, 410,
       stype="eMMC", res="1366x768", os="ChromeOS", weight=1.2),
    _r("Nordwave", "Nord Study 14", "student", 32990, 8, 512, "i3", "igpu", 9, 4.1, 905),
    _r("Lumio", "Lumio One 15", "everyday", 34999, 8, 512, "r5", "igpu", 8, 4.2, 1204),  # budget boundary
    _r("Helix", "Helix Air 14", "everyday", 35000, 8, 512, "i5u", "igpu", 9, 4.2, 733),  # budget boundary
    _r("Orbitron", "Orbit 15 Essential", "everyday", 35001, 16, 512, "r5", "igpu", 8, 4.0, 318),  # boundary
    _r("Zentrik", "Zen 14 Slim", "student", 38990, 16, 512, "i5u", "igpu", 9, 4.3, 589),
    _r("Voltix", "Volt Go 15 Plus", "budget", 36990, 16, 512, "r5", "igpu", 7, 3.8, 266),  # similar name
    _r("Aerion", "Aero 14", "everyday", 44990, 16, 512, "i5u", "igpu", 10, 4.4, 1180),  # price trio
    _r("Nordwave", "Nord Study 14 Plus", "student", 44990, 16, 512, "r7", "igpu", 9, 4.3, 402),  # price trio
    _r("Voltix", "Volt Book 14", "everyday", 44990, 8, 1024, "i5u", "igpu", None, 4.1, 251),  # trio, no battery
    _r("Aerion", "Aero 14 (2025)", "everyday", 47990, 16, 512, "u5", "igpu", 11, 4.5, 96),  # similar name
    _r("Lumio", "Lumio One 15 Pro", "business", 52990, 16, 512, "i5u", "igpu", 10, 4.4, 377),
    _r("Orbitron", "Air 14", "ultraportable", 54990, 16, 512, "i5u", "igpu", 12, 4.3, 512),  # same name,
    _r("Zentrik", "Air 14", "ultraportable", 54990, 16, 1024, "r7", "igpu", 11, 4.4, 310),  # other brand
    _r("Kestrel", "Kestrel B14", "business", 56990, 16, 512, "i5u", "igpu", 11, 4.5, 644),
    _r("Nordwave", "Nord Pro 14", "business", 59999, 16, 512, "i7u", "igpu", 11, 4.4, 221),  # 60k boundary
    _r("Aerion", "Aero 14 Pro", "ultraportable", 60000, 16, 1024, "i7u", "igpu", 12, 4.6, 430),  # 60k boundary
    _r("Helix", "Helix Pro 14", "business", 60001, 16, 512, "i7u", "igpu", 11, 4.4, 150),  # 60k boundary
    _r("Lumio", "Lumio Edge 16", "creator", 62990, 16, 1024, "i5h", "r3050", 7, 4.3, 199),
    _r("Zentrik", "Zen 16 Creator", "creator", 68990, 32, 1024, "r7", "r4050", 8, 4.5, 174),
    _r("Voltix", "Volt G15", "gaming", 59990, 16, 512, "i5h", "g1650", 5, 4.1, 860),
    _r("Orbitron", "Orbit G15", "gaming", 64990, 16, 512, "r7", "r3050", 6, 4.2, 640),  # price pair
    _r("Nordwave", "Nord Forge 15", "gaming", 74990, 16, 1024, "i5h", "r4050", 6, 4.4, 533),
    _r("Voltix", "Volt G16", "gaming", 79990, 16, 1024, "i7h", "r4060", 6, 4.5, 418),  # price trio
    _r("Aerion", "Aero Forge G15", "gaming", 79990, 16, 512, "r7", "r4060", 6, 4.4, 390,
       availability="out_of_stock"),  # out of stock
    _r("Kestrel", "Kestrel Hawk 16", "gaming", 89990, 16, 1024, "i7h", "r4060", 7, 4.5, 266),
    _r("Helix", "Helix Titan 16", "gaming", 99999, 32, 1024, "i7h", "r4070", 7, 4.6, 188),  # 1 lakh boundary
    _r("Zentrik", "Zen Titan 16", "gaming", 100000, 32, 1024, "r9", "r4070", 7, 4.7, 142),  # 1 lakh boundary
    _r("Orbitron", "Orbit Titan 16", "gaming", 100001, 32, 2048, "i7h", "r4070", 7, 4.6, 97),  # boundary
    _r("Lumio", "Lumio Air 13", "ultraportable", 84990, 16, 512, "u7", "igpu", 14, 4.6, 312),
    _r("Aerion", "Aero Studio 16", "creator", 109990, 32, 1024, "u7", "r4060", 9, 4.6, 205),
    _r("Nordwave", "Nord Slate 14", "ultraportable", 89990, 16, 1024, "sx", "igpu", None, 4.2, 133),  # no battery
    _r("Kestrel", "Kestrel X14", "business", 94990, 32, 1024, "u7", "igpu", 13, 4.6, 276),
    _r("Helix", "Helix Studio 16", "creator", 124990, 32, 2048, "i7h", "r4070", 8, 4.7, 118),
    _r("Zentrik", "Zen 14 Ultra", "ultraportable", 119990, 32, 1024, "u7", "igpu", 15, 4.8, 64),
    _r("Orbitron", "Orbit Studio 16", "creator", 139990, 64, 2048, "r9", "r4070", 8, 4.7, 41),
    _r("Voltix", "Volt Elite 14", "business", 79990, 16, 1024, "u7", "igpu", 13, 4.5, 233),  # price trio
    _r("Lumio", "Lumio Pro 15", "business", 72990, 16, 512, "i7u", "igpu", 10, 4.4, 299),
    _r("Kestrel", "Kestrel S14", "student", 31990, 8, 256, "i3", "igpu", 9, 3.9, 712),
    _r("Zentrik", "Zen 15 Value", "budget", 26990, 8, 256, "r3", "igpu", 7, 3.8, 980),
    _r("Orbitron", "Orbit 14 Student", "student", 36990, 8, 512, "r5", "igpu", 9, 4.0, 450),
    _r("Helix", "Helix Go 15", "budget", 28990, 8, 512, "i3", "igpu", 7, 3.9, 660),
    _r("Nordwave", "Nord Study 13", "student", 29990, 8, 256, "i3", "igpu", 8, 4.0, 1320,
       availability="discontinued"),  # discontinued; same price as Kestrel S11
    _r("Lumio", "Lumio One 14", "everyday", 41990, 16, 512, "r5", "igpu", 9, 4.2, 520),
    _r("Aerion", "Aero 15", "everyday", 42990, 16, 512, "i5u", "igpu", 8, 4.3, 611),
    _r("Voltix", "Volt Book 15", "everyday", 48990, 16, 1024, "r7", "igpu", 8, 4.3, 340),
    _r("Kestrel", "Kestrel B15", "business", 57990, 16, 512, "i5u", "igpu", 10, 4.4, 205),
    _r("Helix", "Helix Air 15", "everyday", 49990, 16, 512, "i5u", "igpu", 9, 4.3, 288),
    _r("Zentrik", "Zen 14 Business", "business", 64990, 16, 512, "i7u", "igpu", 11, 4.5, 172),  # price pair
    _r("Nordwave", "Nord Flex 14", "everyday", 53990, 16, 512, "r5", "igpu", None, None, 0),  # unrated, no battery
    _r("Orbitron", "Orbit Air 13", "ultraportable", 66990, 16, 512, "i5u", "igpu", 12, None, 0),  # unrated
    _r("Aerion", "Aero Studio 14", "creator", 94990, 32, 1024, "u7", "igpu", 10, None, 0),  # unrated
    _r("Lumio", "Lumio Hawk 15", "gaming", 69990, 16, 512, "i5h", "r3050", 5, None, 0),  # unrated, price pair
    _r("Kestrel", "Kestrel Hawk 15", "gaming", 69990, 16, 512, "i5h", "r4050", 5, 4.3, 301,
       availability="out_of_stock"),  # out of stock
    _r("Voltix", "Volt Go 14", "student", 33990, 8, 512, "r5", "igpu", 9, 4.1, 210,
       availability="out_of_stock"),  # out of stock
    _r("Helix", "Helix Air 14 (2022)", "everyday", 38990, 8, 512, "i5u", "igpu", 9, 4.0, 880,
       availability="discontinued"),  # discontinued, similar name to Helix Air 14
    _r("Zentrik", "Zen Pro 14", "business", 76990, 16, 1024, "i7u", "igpu", 11, 4.5, 110,
       availability="out_of_stock"),  # out of stock
    _r("Orbitron", "Orbit Studio 14", "creator", 114990, 32, 1024, "u7", "r4060", 9, 4.9, 3,
       availability="out_of_stock"),  # out of stock, 4.9 from only 3 reviews
)


def _display_size(name: str) -> float:
    match = re.search(r"(?<!\d)(11|13|14|15|16)(?!\d)", name)
    if match is None:
        raise ValueError(f"cannot derive a screen size from the laptop name {name!r}")
    return _SIZES[int(match.group(1))]


def _specs(row: LaptopRow) -> dict[str, Any]:
    size = row.over.get("disp", _display_size(row.name))
    seg = row.segment
    cpu_name, cores = CPUS[row.cpu]
    if "res" in row.over:
        res = row.over["res"]
    else:
        res = {"business": "1920x1200", "creator": "2560x1600", "ultraportable": "2880x1800"}.get(
            seg, "1920x1080"
        )
        if seg == "gaming" and row.price >= 80000:
            res = "2560x1440"
    if seg == "creator":
        hz = 120
    elif seg == "gaming":
        hz = 144 if row.price < 80000 else 165
    elif seg == "ultraportable":
        hz = 90 if row.price < 100000 else 120
    else:
        hz = 60
    weight = row.over.get("weight", round(_BASE_WEIGHT[size] + _WEIGHT_ADJUST[seg], 2))
    specs: dict[str, Any] = {
        "ram_gb": row.ram,
        "storage_gb": row.storage,
        "storage_type": row.over.get("stype", "SSD"),
        "cpu": cpu_name,
        "cpu_cores": cores,
        "gpu": GPUS[row.gpu],
        "display_inches": size,
        "display_resolution": res,
        "refresh_rate_hz": hz,
        "weight_kg": weight,
        "os": row.over.get("os", "Windows 11 Pro" if seg == "business" else "Windows 11"),
    }
    if row.battery is not None:
        specs["battery_hours"] = row.battery
    return specs


def _article(size: float) -> str:
    """'an 11.6-inch' / 'a 14.0-inch'."""
    return "an" if str(size).startswith(("8", "11", "18")) else "a"


def _description(row: LaptopRow, specs: dict[str, Any], index: int) -> str:
    parts = [
        f"{row.name} is {_PHRASE[row.segment]} laptop with {_article(specs['display_inches'])} "
        f"{specs['display_inches']}-inch "
        f"{specs['display_resolution']} display, {specs['cpu']} and {specs['ram_gb']}GB RAM with "
        f"{storage_label(specs['storage_gb'])} {specs['storage_type']} storage."
    ]
    if specs["gpu"] != "Integrated":
        parts.append(f"Dedicated {specs['gpu'].replace('NVIDIA GeForce ', '')} graphics handle demanding workloads.")
    if "battery_hours" in specs:
        parts.append(f"Battery life is rated at up to {specs['battery_hours']} hours.")
    parts.append(pick(_TAGLINES[row.segment], index))
    return " ".join(parts)


def _features(row: LaptopRow, specs: dict[str, Any]) -> list[str]:
    feats = list(_BASE_FEATURES[row.segment])
    if specs["gpu"] != "Integrated":
        feats.append(specs["gpu"].replace("NVIDIA GeForce ", "") + " graphics")
    if specs["refresh_rate_hz"] >= 120 and row.segment != "gaming":
        feats.append(f"{specs['refresh_rate_hz']}Hz display")
    if specs.get("battery_hours", 0) >= 13:
        feats.append("All-day battery life")
    if specs["ram_gb"] >= 32:
        feats.append(f"{specs['ram_gb']}GB RAM for heavy multitasking")
    if specs["os"] == "ChromeOS":
        feats = ["Chrome OS", "Lightweight body", "Fast boot"]
    return feats[:6]


def build_laptops() -> list[Record]:
    records: list[Record] = []
    for index, row in enumerate(ROWS):
        specs = _specs(row)
        records.append(
            make_record(
                product_id=f"LAP-{index + 1:04d}",
                name=row.name,
                brand=row.brand,
                category=LAPTOP,
                description=_description(row, specs, index),
                price=row.price,
                specifications=specs,
                features=_features(row, specs),
                rating=row.rating,
                rating_count=row.count,
                availability=row.availability,
            )
        )
    return records

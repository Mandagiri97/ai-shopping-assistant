"""40 synthetic smartphones. Brands and models are fictional; chipsets use real part names."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.catalogue._common import IN_STOCK, SMARTPHONE, Record, make_record, pick, storage_label

CHIPSETS: dict[str, str] = {
    "u9": "Unisoc T606",
    "h85": "MediaTek Helio G85",
    "h99": "MediaTek Helio G99",
    "d6080": "MediaTek Dimensity 6080",
    "d7050": "MediaTek Dimensity 7050",
    "d8200": "MediaTek Dimensity 8200",
    "d9200": "MediaTek Dimensity 9200",
    "s680": "Snapdragon 680",
    "s695": "Snapdragon 695",
    "s7g2": "Snapdragon 7s Gen 2",
    "s7g3": "Snapdragon 7 Gen 3",
    "s8g2": "Snapdragon 8 Gen 2",
    "s8g3": "Snapdragon 8 Gen 3",
}
# segment -> (display size, display type, refresh rate)
_PROFILE = {
    "budget": (6.6, "LCD", 90),
    "mid": (6.67, "AMOLED", 120),
    "upper": (6.7, "AMOLED", 120),
    "flagship": (6.8, "LTPO AMOLED", 120),
    "gaming": (6.78, "AMOLED", 144),
    "camera": (6.7, "LTPO AMOLED", 120),
    "compact": (6.1, "AMOLED", 120),
}
_PHRASE = {
    "budget": "an affordable",
    "mid": "a feature-rich mid-range",
    "upper": "a fast upper mid-range",
    "flagship": "a flagship-class",
    "gaming": "a gaming-focused",
    "camera": "a camera-focused flagship",
    "compact": "a compact, easy-to-hold",
}
_TAGLINES = {
    "budget": ("A dependable first smartphone for calls, messaging, maps and video.",
               "Simple, reliable and easy on the wallet."),
    "mid": ("A smooth all-rounder for social media, streaming and everyday photography.",
            "Good value for people who want a bright display and a long-lasting battery."),
    "upper": ("Responsive performance and a refined display for demanding daily use.",
              "Strong multitasking and camera quality without flagship pricing."),
    "flagship": ("Top-tier performance, display and cameras for power users.",
                 "A premium experience for photography, gaming and productivity."),
    "gaming": ("Built for long gaming sessions with fast refresh rates and a large battery.",),
    "camera": ("Designed around photography, with an advanced multi-lens camera system.",),
    "compact": ("Powerful in a smaller body that fits comfortably in one hand.",),
}
_BASE_FEATURES = {
    "budget": ["Fast charging", "Dual SIM", "Headphone jack"],
    "mid": ["Fast charging", "In-display fingerprint sensor", "Dual SIM"],
    "upper": ["Fast charging", "In-display fingerprint sensor", "Stereo speakers"],
    "flagship": ["Fast wired charging", "Wireless charging", "Stereo speakers", "IP68 dust and water resistance"],
    "gaming": ["Gaming mode", "Vapour chamber cooling", "Fast charging", "Shoulder triggers"],
    "camera": ["Optical image stabilisation", "4K video recording", "Wireless charging", "IP68 dust and water resistance"],
    "compact": ["Fast charging", "Stereo speakers", "IP68 dust and water resistance"],
}


@dataclass(frozen=True)
class PhoneRow:
    brand: str
    name: str
    segment: str
    price: int
    ram: int
    storage: int
    chip: str
    battery: int
    camera: int
    network: str
    availability: str = IN_STOCK
    rating: float | None = None
    count: int = 0
    drop: tuple[str, ...] = field(default_factory=tuple)  # spec keys deliberately missing


def _r(brand, name, seg, price, ram, storage, chip, bat, cam, net, rating, count, availability=IN_STOCK, drop=()):
    return PhoneRow(brand, name, seg, price, ram, storage, chip, bat, cam, net,
                    availability, rating, count, tuple(drop))  # fmt: skip


ROWS: tuple[PhoneRow, ...] = (
    _r("Novae", "Nova A1", "budget", 6999, 3, 32, "u9", 5000, 8, "4G", 3.6, 2210),
    _r("Ravel", "Ravel Spark 5", "budget", 7999, 4, 64, "u9", 5000, 13, "4G", 3.8, 1840),
    _r("Quanta", "Q Lite 2", "budget", 9499, 4, 64, "h85", 5000, 13, "4G", 3.9, 1320),
    _r("Novae", "Nova A2", "budget", 9999, 4, 128, "h85", 5000, 13, "4G", 4.0, 2760),  # 10k boundary
    _r("Tessera", "Tess 3", "budget", 10999, 6, 128, "h99", 5000, 50, "4G", 4.0, 1480),
    _r("Pixora", "Pix M1", "budget", 11999, 6, 128, "h99", 5000, 50, "4G", 4.1, 1930),
    _r("Ravel", "Ravel Spark 5 Plus", "budget", 12999, 6, 128, "d6080", 5000, 50, "5G", 4.1, 1120),
    _r("Vantis", "Vantis V1", "mid", 13999, 6, 128, "d6080", 5000, 50, "5G", 4.1, 870),
    _r("Novae", "Nova X5", "mid", 14999, 8, 128, "s695", 5000, 50, "5G", 4.2, 3105),
    _r("Quanta", "Q Nord 5G", "mid", 15999, 8, 128, "d6080", 5000, 50, "5G", 4.1, 640),
    _r("Tessera", "Tess 5", "mid", 16999, 8, 128, "s695", 5000, 64, "5G", 4.2, 905),  # price pair
    _r("Pixora", "Pix M3", "mid", 17999, 8, 256, "s7g2", 5000, 64, "5G", 4.3, 760, availability="out_of_stock"),
    _r("Ravel", "Ravel Edge 5", "mid", 18999, 8, 256, "d7050", 5000, 64, "5G", 4.2, 520, drop=("refresh_rate_hz",)),
    _r("Novae", "Nova X5 Pro", "mid", 19999, 8, 256, "s7g2", 5000, 108, "5G", 4.3, 1450),  # 20k boundary
    _r("Vantis", "Vantis V3", "mid", 20000, 8, 256, "d7050", 5000, 108, "5G", 4.2, 690),  # 20k boundary
    _r("Quanta", "Q Flow 5G", "mid", 20001, 12, 256, "s7g2", 5000, 108, "5G", 4.4, 410),  # 20k boundary
    _r("Tessera", "Tess 7", "mid", 22999, 8, 256, "d7050", 5000, 50, "5G", 4.2, 380),
    _r("Pixora", "Pix P5", "upper", 24999, 12, 256, "s7g3", 5000, 50, "5G", 4.4, 715),  # price pair
    _r("Ravel", "Ravel Edge 5 Pro", "upper", 24999, 8, 128, "s7g3", 5000, 50, "5G", 4.3, 330),  # price pair
    _r("Novae", "Nova S7", "upper", 27999, 12, 256, "s7g3", 4800, 64, "5G", 4.4, 560),
    _r("Vantis", "Vantis V5", "upper", 29999, 12, 256, "d8200", 5000, 64, "5G", 4.4, 482),
    _r("Quanta", "Q Flow Pro", "upper", 32999, 12, 256, "d8200", 5000, 50, "5G", 4.5, 290),
    _r("Tessera", "Tess 9", "upper", 34999, 12, 256, "d8200", 5000, 50, "5G", 4.5, 344),  # price pair
    _r("Pixora", "Pix P7", "upper", 39999, 12, 256, "s8g2", 4800, 50, "5G", 4.5, 268),
    _r("Novae", "Nova S9", "upper", 44999, 12, 512, "s8g2", 5000, 50, "5G", 4.6, 231,
       availability="out_of_stock"),  # price pair, out of stock
    _r("Ravel", "Ravel Ultra 5", "flagship", 49999, 12, 256, "s8g2", 5000, 50, "5G", 4.6, 187),  # 50k boundary
    _r("Vantis", "Vantis V9", "flagship", 50000, 12, 256, "s8g2", 5000, 50, "5G", 4.5, 164),  # 50k boundary
    _r("Quanta", "Q Ultra", "flagship", 50001, 12, 512, "s8g3", 5000, 50, "5G", 4.6, 133),  # 50k boundary
    _r("Pixora", "Pix Pro 9", "flagship", 59999, 12, 256, "s8g3", 5000, 50, "5G", 4.6, 142, drop=("main_camera_mp",)),
    _r("Novae", "Nova S9 Pro", "flagship", 69999, 12, 512, "s8g3", 5200, 50, "5G", 4.7, 118),
    _r("Tessera", "Tess Ultra", "flagship", 79999, 16, 512, "d9200", 5400, 200, "5G", 4.7, 96),
    _r("Ravel", "Ravel Ultra 5 Max", "flagship", 89999, 16, 1024, "s8g3", 5500, 200, "5G", 4.8, 77),
    _r("Quanta", "Q Ultra Max", "flagship", 109999, 16, 1024, "s8g3", 5500, 200, "5G", 4.8, 52,
       availability="out_of_stock"),  # out of stock
    _r("Vantis", "Vantis Blaze", "gaming", 34999, 12, 256, "s8g2", 6000, 50, "5G", 4.4, 301),  # price pair
    _r("Pixora", "Pix Gamer X", "gaming", 44999, 16, 512, "s8g3", 6000, 50, "5G", 4.5, 205),  # price pair
    _r("Tessera", "Tess Cam 9", "camera", 54999, 12, 256, "d9200", 5000, 200, "5G", 4.9, 4),  # 4.9 from 4 reviews
    _r("Novae", "Nova Mini", "compact", 31999, 8, 128, "s7g3", 4300, 50, "5G", None, 0),  # unrated
    _r("Quanta", "Q Nord 4G", "budget", 12499, 4, 128, "h99", 5000, 50, "4G", 4.0, 910,
       availability="discontinued"),  # discontinued
    _r("Ravel", "Ravel Edge 4", "mid", 16999, 6, 128, "s680", 5000, 50, "4G", 4.1, 1280,
       availability="discontinued"),  # discontinued, price pair
    _r("Vantis", "Vantis V1 Lite", "budget", 8499, 4, 64, "u9", 5000, 8, "4G", None, 0),  # unrated
)


def _specs(row: PhoneRow) -> dict[str, Any]:
    size, display_type, hz = _PROFILE[row.segment]
    if row.segment == "budget" and row.price < 9000:
        hz = 60
    if row.segment == "mid" and row.price < 16000:
        display_type = "LCD"
    specs: dict[str, Any] = {
        "ram_gb": row.ram,
        "storage_gb": row.storage,
        "display_inches": size,
        "display_type": display_type,
        "refresh_rate_hz": hz,
        "battery_mah": row.battery,
        "main_camera_mp": row.camera,
        "chipset": CHIPSETS[row.chip],
        "network": row.network,
        "os": "Android 13" if row.price < 12000 else "Android 14",
    }
    for key in row.drop:
        del specs[key]
    return specs


def _description(row: PhoneRow, specs: dict[str, Any], index: int) -> str:
    display = f"{specs['display_inches']}-inch {specs['display_type']} display"
    if "refresh_rate_hz" in specs:
        display += f" at {specs['refresh_rate_hz']}Hz"
    parts = [
        f"{row.name} is {_PHRASE[row.segment]} smartphone with a {display}, powered by "
        f"{specs['chipset']} with {specs['ram_gb']}GB RAM and {storage_label(specs['storage_gb'])} storage."
    ]
    battery = f"It packs a {specs['battery_mah']}mAh battery"
    if "main_camera_mp" in specs:
        battery += f" and a {specs['main_camera_mp']}MP main camera"
    parts.append(f"{battery}, and supports {specs['network']} networks.")
    parts.append(pick(_TAGLINES[row.segment], index))
    return " ".join(parts)


def _features(row: PhoneRow, specs: dict[str, Any]) -> list[str]:
    feats = list(_BASE_FEATURES[row.segment])
    if specs["network"] == "5G":
        feats.insert(0, "5G connectivity")
    if specs["battery_mah"] >= 5500:
        feats.append("Extra-large battery")
    return feats[:6]


def build_smartphones() -> list[Record]:
    records: list[Record] = []
    for index, row in enumerate(ROWS):
        specs = _specs(row)
        records.append(
            make_record(
                product_id=f"PHN-{index + 1:04d}",
                name=row.name,
                brand=row.brand,
                category=SMARTPHONE,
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

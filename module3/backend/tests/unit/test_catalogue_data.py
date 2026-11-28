"""Structure of the synthetic catalogue: sizes, uniqueness and every deliberate edge case.

No database and no Pydantic here, only the plain catalogue data.
"""
import re
from collections import Counter, defaultdict
from decimal import Decimal

from app.catalogue import EXPECTED_CATEGORY_COUNTS, build_catalogue_records, catalogue_stats

RECORDS = build_catalogue_records()
BY_CATEGORY = defaultdict(list)
for _record in RECORDS:
    BY_CATEGORY[_record["category"]].append(_record)

ID_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]{2,31}$")  # same rule as the database CHECK
CORE_SPEC_KEYS = {
    "laptop": {"ram_gb", "storage_gb", "cpu", "display_inches", "battery_hours"},
    "smartphone": {"ram_gb", "storage_gb", "chipset", "battery_mah", "main_camera_mp", "refresh_rate_hz"},
    "headphones": {"type", "connectivity", "noise_cancelling", "battery_hours"},
    "smartwatch": {"display_inches", "battery_days", "gps", "spo2"},
}
BOUNDARY_PRICES = {
    "laptop": [34999, 35000, 35001, 59999, 60000, 60001, 99999, 100000, 100001],
    "smartphone": [9999, 19999, 20000, 20001, 49999, 50000, 50001],
    "headphones": [4999, 5000, 5001],
    "smartwatch": [9999, 10000, 10001],
}


def price(record) -> Decimal:
    return Decimal(record["price"])


# ------------------------------------------------------------------ size and distribution
def test_catalogue_has_at_least_150_products():
    assert len(RECORDS) >= 150


def test_category_distribution_matches_the_requirements():
    assert {c: len(items) for c, items in BY_CATEGORY.items()} == EXPECTED_CATEGORY_COUNTS
    assert EXPECTED_CATEGORY_COUNTS == {"laptop": 60, "smartphone": 40, "headphones": 25, "smartwatch": 25}


def test_catalogue_is_deterministic():
    assert build_catalogue_records() == build_catalogue_records()


# ------------------------------------------------------------------ identity and uniqueness
def test_product_ids_are_unique_valid_and_prefixed_by_category():
    ids = [r["product_id"] for r in RECORDS]
    assert len(ids) == len(set(ids))
    assert all(ID_PATTERN.match(i) for i in ids)
    prefixes = {"laptop": "LAP-", "smartphone": "PHN-", "headphones": "HDP-", "smartwatch": "WCH-"}
    for record in RECORDS:
        assert record["product_id"].startswith(prefixes[record["category"]])


def test_brand_and_name_pairs_are_unique():
    """The database has UNIQUE(brand, name): similar names are fine, identical pairs are not."""
    pairs = [(r["brand"], r["name"]) for r in RECORDS]
    assert len(pairs) == len(set(pairs))


def test_ids_in_each_category_are_sequential_from_one():
    for items in BY_CATEGORY.values():
        numbers = [int(r["product_id"].split("-")[1]) for r in items]
        assert numbers == list(range(1, len(items) + 1))


# ------------------------------------------------------------------ field validity
def test_every_record_has_exactly_the_expected_fields():
    expected = {
        "product_id", "name", "description", "category", "brand", "price",
        "specifications", "features", "rating", "rating_count", "availability",
    }  # fmt: skip
    assert all(set(r) == expected for r in RECORDS)


def test_prices_are_positive_two_decimal_strings():
    for record in RECORDS:
        assert re.fullmatch(r"\d{3,7}\.00", record["price"]), record["product_id"]
        assert price(record) > 0


def test_ratings_are_consistent_with_rating_counts():
    for record in RECORDS:
        if record["rating"] is None:
            assert record["rating_count"] == 0, record["product_id"]
        else:
            assert 0 <= Decimal(record["rating"]) <= 5
            assert record["rating_count"] > 0, record["product_id"]


def test_text_fields_are_not_blank_and_features_are_sane():
    for record in RECORDS:
        assert record["name"].strip() and record["brand"].strip() and record["description"].strip()
        assert record["category"] == record["category"].lower()
        assert 1 <= len(record["features"]) <= 6
        assert all(0 < len(f) <= 200 for f in record["features"])
        assert len(record["features"]) == len(set(record["features"]))


def test_specifications_are_json_objects_with_numbers_stored_as_numbers():
    for record in RECORDS:
        specs = record["specifications"]
        assert isinstance(specs, dict) and specs
        for key in ("ram_gb", "storage_gb", "battery_hours", "battery_mah", "battery_days", "refresh_rate_hz"):
            if key in specs:
                assert isinstance(specs[key], int), (record["product_id"], key)
        for key in ("display_inches", "weight_kg", "driver_mm"):
            if key in specs:
                assert isinstance(specs[key], (int, float)), (record["product_id"], key)


# ------------------------------------------------------------------ deliberate edge cases
def test_availability_counts():
    counts = Counter(r["availability"] for r in RECORDS)
    assert counts["out_of_stock"] == 12
    assert counts["discontinued"] == 6
    assert counts["in_stock"] == len(RECORDS) - 18
    assert set(counts) == {"in_stock", "out_of_stock", "discontinued"}


def test_every_category_has_out_of_stock_discontinued_and_unrated_products():
    for category, items in BY_CATEGORY.items():
        statuses = {r["availability"] for r in items}
        assert {"in_stock", "out_of_stock", "discontinued"} <= statuses, category
        assert any(r["rating"] is None for r in items), category


def test_ten_products_have_no_rating():
    assert sum(1 for r in RECORDS if r["rating"] is None) == 10


def test_some_products_have_a_top_rating_from_very_few_reviews():
    tiny = [r for r in RECORDS if r["rating"] is not None and Decimal(r["rating"]) >= Decimal("4.8") and r["rating_count"] <= 5]
    assert len(tiny) >= 3


def test_products_sit_exactly_on_and_around_budget_boundaries():
    for category, boundaries in BOUNDARY_PRICES.items():
        prices = {int(price(r)) for r in BY_CATEGORY[category]}
        missing = [b for b in boundaries if b not in prices]
        assert not missing, (category, missing)


def test_each_category_has_products_with_identical_prices():
    for category, items in BY_CATEGORY.items():
        groups = Counter(price(r) for r in items)
        assert sum(1 for n in groups.values() if n >= 2) >= 2, category


def test_identical_prices_are_not_always_identical_products():
    laptops_at_44990 = [r for r in BY_CATEGORY["laptop"] if price(r) == Decimal("44990")]
    assert len(laptops_at_44990) >= 3
    assert len({(r["specifications"]["ram_gb"], r["specifications"]["storage_gb"]) for r in laptops_at_44990}) >= 2


def test_similar_names_exist_within_one_brand_and_across_brands():
    by_brand = defaultdict(list)
    for r in RECORDS:
        by_brand[r["brand"]].append(r["name"])
    same_brand_prefix = [
        (a, b) for names in by_brand.values() for a in names for b in names if a != b and b.startswith(a + " ")
    ]
    assert len(same_brand_prefix) >= 5  # e.g. "Aero 14" / "Aero 14 Pro"
    brands_per_name = defaultdict(set)
    for r in RECORDS:
        brands_per_name[r["name"]].add(r["brand"])
    assert any(len(b) >= 2 for b in brands_per_name.values())  # same model name, different brands


def test_specifications_differ_between_products():
    laptops = BY_CATEGORY["laptop"]
    assert {r["specifications"]["ram_gb"] for r in laptops} >= {8, 16, 32, 64}
    assert {r["specifications"]["storage_gb"] for r in laptops} >= {128, 256, 512, 1024, 2048}
    assert len({r["specifications"]["cpu"] for r in laptops}) >= 8
    assert {r["specifications"]["gpu"] == "Integrated" for r in laptops} == {True, False}
    phones = BY_CATEGORY["smartphone"]
    assert {r["specifications"]["network"] for r in phones} == {"4G", "5G"}
    assert {r["specifications"]["type"] for r in BY_CATEGORY["headphones"]} >= {"over-ear", "in-ear", "on-ear", "neckband"}


def test_some_products_are_missing_core_specifications():
    missing = [
        r["product_id"]
        for r in RECORDS
        if not CORE_SPEC_KEYS[r["category"]] <= set(r["specifications"])
    ]
    assert len(missing) >= 5


def test_cheap_products_exist_for_no_match_scenarios():
    assert sum(1 for r in BY_CATEGORY["laptop"] if price(r) < 30000) >= 3
    assert sum(1 for r in BY_CATEGORY["smartphone"] if price(r) < 10000) >= 3


def test_laptops_cover_the_budget_bands_used_in_the_test_scenarios():
    laptops = BY_CATEGORY["laptop"]
    assert sum(1 for r in laptops if price(r) <= 60000) >= 20
    assert sum(1 for r in laptops if price(r) > 100000) >= 3
    gaming = [r for r in laptops if r["specifications"]["gpu"] != "Integrated"]
    assert len(gaming) >= 10


# ------------------------------------------------------------------ stats helper
def test_catalogue_stats_summarises_the_catalogue():
    assert catalogue_stats(RECORDS) == {
        "total": 150,
        "by_category": EXPECTED_CATEGORY_COUNTS,
        "by_availability": {"in_stock": 132, "out_of_stock": 12, "discontinued": 6},
        "unrated": 10,
    }

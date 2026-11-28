from types import SimpleNamespace

from app.catalogue import build_catalogue_records
from app.services.product_text import build_product_text, content_hash


def product(**over):
    base = dict(
        name="Aero Lite 14", brand="Aerion", category="laptop",
        description="A lightweight laptop for students.", features=["Backlit keyboard", "HD webcam"],
        specifications={"ram_gb": 8, "ecg": False, "ports": ["USB-C", "HDMI"], "note": None},
        price=24990, availability="in_stock", rating=3.9,
    )
    base.update(over)
    return SimpleNamespace(**base)


def test_text_contains_the_descriptive_fields():
    text = build_product_text(product())
    for expected in ("Aero Lite 14", "Aerion", "laptop", "lightweight laptop for students",
                     "Backlit keyboard", "ram gb: 8", "ecg: no", "ports: USB-C, HDMI"):
        assert expected in text


def test_volatile_facts_are_not_part_of_the_text():
    text = build_product_text(product())
    assert "24990" not in text and "in_stock" not in text and "3.9" not in text
    assert "note" not in text  # None values are skipped


def test_text_is_deterministic_regardless_of_spec_key_order():
    a = product(specifications={"b": 1, "a": 2})
    b = product(specifications={"a": 2, "b": 1})
    assert build_product_text(a) == build_product_text(b)


def test_missing_features_and_specs_are_fine():
    text = build_product_text(product(features=[], specifications={}))
    assert "Features" not in text and "Specifications" not in text


def test_hash_changes_with_content_category_or_brand_only():
    base = content_hash("t", "laptop", "Aerion")
    assert base == content_hash("t", "laptop", "Aerion")
    assert base != content_hash("t2", "laptop", "Aerion")
    assert base != content_hash("t", "phone", "Aerion")
    assert base != content_hash("t", "laptop", "Other")


def test_every_catalogue_product_produces_non_empty_unique_text():
    texts = []
    for r in build_catalogue_records():
        texts.append(build_product_text(SimpleNamespace(**r)))
    assert all(texts) and len(set(texts)) == len(texts)

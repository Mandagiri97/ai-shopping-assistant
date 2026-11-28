import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.llm.errors import ContextBuildError
from app.services.context_builder import ContextBuilder, clean_specifications, format_price
from tests.assistant_rows import AIR, PRO, TITAN, row


def build(rows, **kw):
    ctx = ContextBuilder(**kw).build(rows)
    return ctx, json.loads(ctx.text)["products"]


def test_each_product_is_a_separate_object_with_id_and_database_values():
    ctx, products = build([AIR, PRO, TITAN])
    assert [p["product_id"] for p in products] == ["LAP-0001", "LAP-0002", "LAP-0003"] == ctx.included_ids
    first = products[0]
    assert first["name"] == "Air 14" and first["brand"] == "Zentrik" and first["category"] == "laptop"
    assert first["price_inr"] == "54990.00" and first["availability"] == "in_stock"
    assert first["specifications"]["ram_gb"] == 16 and first["features"] == ["backlit keyboard"]
    assert "thin laptop" in first["description"]
    assert ctx.products["LAP-0001"] is AIR  # the PostgreSQL row itself is kept for validation


def test_only_fields_present_in_the_database_are_emitted():
    bare = row("LAP-0009", "Bare", "X", "1000.00", description="", specs={})
    bare.features = []
    _, (p,) = build([bare])
    assert set(p) == {"product_id", "name", "brand", "category", "price_inr", "availability"}
    assert "rating" not in p  # unrated stays absent: the model must not see a made-up 0


def test_null_and_empty_specifications_are_dropped():
    assert clean_specifications({"a": None, "b": "", "c": [], "d": {}, "e": 0, "f": False, "g": "ok"}) == {"e": 0, "f": False, "g": "ok"}


def test_rating_and_count_included_when_present():
    _, (p, *_) = build([AIR])
    assert p["rating"] == "4.35" and p["rating_count"] == 10


def test_scores_and_chroma_metadata_are_never_sent():
    hit_like = SimpleNamespace(**AIR.__dict__, similarity=0.93, metadata={"price": "1"})
    ctx, _ = build([hit_like])
    assert "similarity" not in ctx.text and "0.93" not in ctx.text and "metadata" not in ctx.text


def test_context_is_size_limited_and_reports_what_was_omitted():
    many = [row(f"LAP-{i:04d}", f"Model {i}", "Zentrik", "1000.00", description="word " * 100) for i in range(1, 30)]
    ctx, products = build(many, max_chars=3000)
    assert len(ctx.text) <= 3000 and ctx.truncated
    assert len(products) == len(ctx.included_ids) and len(ctx.included_ids) + len(ctx.omitted_ids) == 29
    assert set(ctx.products) == set(ctx.included_ids)


def test_long_descriptions_are_trimmed():
    _, (p,) = build([row("LAP-0001", "A", "B", "10.00", description="x" * 5000)])
    assert len(p["description"]) <= 300


def test_compact_form_is_used_before_dropping_a_product():
    big = row("LAP-0001", "Big", "B", "10.00", description="d" * 300, features=["f" * 90] * 8,
              specs={f"k{i:02d}": "v" * 100 for i in range(20)})
    full = len(ContextBuilder(max_chars=100000).build([big]).text)
    ctx, products = build([big], max_chars=full - 200)
    assert ctx.included_ids == ["LAP-0001"] and "description" not in products[0]


def test_duplicates_are_included_once():
    ctx, products = build([AIR, AIR])
    assert len(products) == 1


def test_empty_input_gives_an_empty_valid_context():
    ctx, products = build([])
    assert products == [] and not ctx.truncated and ctx.included_ids == []


@pytest.mark.parametrize("broken", [
    SimpleNamespace(product_id="LAP-0001"),                                   # attributes missing
    row("LAP-0001", "N", "B", "0.00"),                                         # non-positive price
    SimpleNamespace(**{**row("LAP-0001", "", "B", "5.00").__dict__}),          # empty name
])
def test_unusable_rows_raise_a_context_error(broken):
    with pytest.raises(ContextBuildError):
        ContextBuilder().build([broken])


def test_one_product_that_cannot_fit_raises():
    with pytest.raises(ContextBuildError):
        ContextBuilder(max_chars=500).build([row("LAP-0001", "N" * 600, "B", "5.00")])


def test_format_price_is_exact():
    assert format_price(Decimal("54990")) == "54990.00" and format_price("1499.5") == "1499.50"
    for bad in (None, "abc", Decimal("NaN"), 0, -1):
        with pytest.raises(ValueError):
            format_price(bad)


def test_max_chars_too_small_is_rejected():
    with pytest.raises(ValueError):
        ContextBuilder(max_chars=100)

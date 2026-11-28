from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from app.services.response_validator import ResponseValidator
from tests.assistant_rows import AIR, PRO, TITAN, catalogue


def out(answer, rec=(), general=None, comparison=None, follow=(), missing=()):
    return NS(answer=answer, general_advice=general, recommended_product_ids=list(rec), comparison=comparison,
              follow_up_questions=list(follow), missing_information=list(missing))


def run(output, products=None, budgets=()):
    return ResponseValidator().validate(output, catalogue() if products is None else products, budgets=budgets)


def test_a_fully_supported_answer_passes_untouched():
    r = run(out("The Zentrik Air 14 [LAP-0001] costs ₹54,990 and is in stock. It has 16GB RAM and 1TB storage.", ["LAP-0001"]),
            budgets=[Decimal(80000)])
    assert r.status == "passed" and r.usable and not r.issues
    assert r.recommended_product_ids == ["LAP-0001"] and r.referenced_product_ids == ["LAP-0001"]
    assert "₹54,990" in r.answer


# ------------------------------------------------------------------ product IDs

def test_unsupported_product_id_in_the_recommendation_list_is_removed():
    r = run(out("The Air 14 [LAP-0001] is good.", ["LAP-0001", "LAP-9999"]))
    assert r.recommended_product_ids == ["LAP-0001"] and r.issue_codes == ["unknown_product_id"] and r.status == "repaired"


def test_unsupported_product_id_in_the_text_drops_that_sentence():
    r = run(out("A great pick is LAP-0099 for coding. The Zentrik Air 14 [LAP-0001] is in stock.", ["LAP-0001"]))
    assert "LAP-0099" not in r.answer and "LAP-0001" in r.answer and r.issue_codes == ["unknown_product_id"]


def test_bracketed_ids_are_checked_even_with_unusual_digit_counts_and_case():
    r = run(out("Try [lap-7]. The Air 14 [LAP-0001] is fine."))
    assert "lap-7" not in r.answer and r.issue_codes == ["unknown_product_id"]


def test_product_that_was_not_retrieved_cannot_be_recommended():
    only_air = {"LAP-0001": AIR}
    r = run(out("Also consider the Titan [LAP-0003].", ["LAP-0003"]), only_air)
    assert r.recommended_product_ids == [] and not r.usable


def test_lowercase_ids_in_the_list_are_normalised():
    assert run(out("The Air 14 [LAP-0001].", ["lap-0001"])).recommended_product_ids == ["LAP-0001"]


# ------------------------------------------------------------------ prices

def test_wrong_price_drops_the_sentence_and_keeps_the_rest():
    r = run(out("The Zentrik Air 14 [LAP-0001] costs ₹49,990. It is a thin laptop."))
    assert r.issue_codes == ["price_mismatch"] and "49,990" not in r.answer and "thin laptop" in r.answer


@pytest.mark.parametrize("text", ["It costs Rs. 54,000.", "The Air 14 is priced at INR 54000.", "Only 54000 rupees!"])
def test_price_formats_are_all_detected(text):
    assert run(out(f"The Air 14 [LAP-0001] is great. {text}")).issue_codes == ["price_mismatch"]


def test_another_products_price_attributed_to_this_one_is_a_mismatch():
    r = run(out("The Zentrik Air 14 [LAP-0001] costs ₹74,990."))
    assert r.issue_codes == ["price_mismatch"]


def test_budget_price_differences_and_approximations_are_allowed():
    r = run(out("Both fit under ₹80,000. The Air 14 [LAP-0001] is ₹20,000 cheaper than the Air 14 Pro [LAP-0002], about ₹55k."),
            budgets=[Decimal(80000)])
    assert r.status == "passed"


def test_price_without_any_matching_product_or_budget_is_rejected():
    assert run(out("Laptops cost around ₹12,345 these days."), budgets=[Decimal(80000)]).issue_codes == ["price_mismatch"]


# ------------------------------------------------------------------ availability

def test_out_of_stock_product_claimed_in_stock_is_rejected():
    r = run(out("The Air 14 Pro [LAP-0002] is in stock and ready to ship."))
    assert r.issue_codes == ["availability_mismatch"] and not r.usable


def test_in_stock_product_claimed_out_of_stock_is_rejected():
    assert run(out("The Air 14 [LAP-0001] is out of stock.")).issue_codes == ["availability_mismatch"]


def test_discontinued_claims_must_match():
    assert run(out("The Zentrik Air 14 [LAP-0001] is discontinued.")).issue_codes == ["availability_mismatch"]
    assert run(out("The Titan [LAP-0003] is discontinued.")).status == "passed"
    assert run(out("The Titan [LAP-0003] is available now.")).issue_codes == ["availability_mismatch"]


def test_negated_phrases_are_not_read_as_positive_claims():
    assert run(out("The Air 14 Pro [LAP-0002] is not in stock right now.")).status == "passed"
    assert run(out("The Air 14 Pro [LAP-0002] is currently unavailable.")).status == "passed"


def test_mixed_availability_in_one_sentence_is_attributed_per_clause():
    r = run(out("The Air 14 [LAP-0001] is in stock while the Air 14 Pro [LAP-0002] is out of stock."))
    assert r.status == "passed"
    swapped = run(out("The Air 14 [LAP-0001] is out of stock while the Air 14 Pro [LAP-0002] is in stock."))
    assert swapped.issue_codes == ["availability_mismatch"]


def test_a_following_sentence_inherits_the_product_it_refers_to():
    assert run(out("The Titan [LAP-0003] is a strong choice. It is in stock.")).issue_codes == ["availability_mismatch"]
    assert run(out("The Air 14 [LAP-0001] is a strong choice. It is in stock.")).status == "passed"


def test_available_in_a_colour_is_not_an_availability_claim():
    assert run(out("The Air 14 Pro [LAP-0002] is available in silver and grey.")).status == "passed"


def test_products_are_recognised_by_name_without_an_id():
    assert run(out("The Zentrik Air 14 Pro is in stock.")).issue_codes == ["availability_mismatch"]
    # the shorter name must not be matched inside the longer one
    assert run(out("The Zentrik Air 14 Pro is out of stock, but the Zentrik Air 14 is in stock.")).status == "passed"


# ------------------------------------------------------------------ specifications and ratings

def test_unsupported_specification_numbers_are_rejected():
    assert run(out("The Zentrik Air 14 [LAP-0001] has 32GB RAM.")).issue_codes == ["unsupported_specification"]
    assert run(out("The Zentrik Air 14 [LAP-0001] has a 5000mAh battery.")).issue_codes == ["unsupported_specification"]


def test_supported_specifications_including_unit_conversion_pass():
    r = run(out("The Zentrik Air 14 [LAP-0001] has 1TB storage, 16GB RAM and 11 hours of battery."))
    assert r.status == "passed"


def test_ratings_must_match_the_record():
    assert run(out("The Air 14 [LAP-0001] is rated 4.4 out of 5.")).status == "passed"
    assert run(out("The Air 14 [LAP-0001] is rated 4.9 out of 5.")).issue_codes == ["unsupported_rating"]
    unrated = run(out("The Titan [LAP-0003] has 4 stars."))
    assert unrated.issue_codes == ["unsupported_rating"]


def test_general_advice_may_state_generic_numbers_but_not_product_facts():
    r = run(out("The Air 14 [LAP-0001] suits programming.", general="16GB RAM is a good baseline. The Air 14 costs ₹10,000."))
    assert r.issue_codes == ["price_mismatch"] and r.general_advice == "16GB RAM is a good baseline."


# ------------------------------------------------------------------ comparison

def _comparison(rows, ids=("LAP-0001", "LAP-0002"), summary="The Air 14 [LAP-0001] is cheaper."):
    return NS(product_ids=list(ids), summary=summary,
              rows=[NS(attribute=a, values=v) for a, v in rows])


def test_comparison_cells_are_checked_against_each_products_record():
    cmp_ = _comparison([
        ("RAM", {"LAP-0001": "16 GB", "LAP-0002": "16 GB"}),
        ("Price", {"LAP-0001": "₹54,990", "LAP-0002": "₹74,990"}),
        ("Availability", {"LAP-0001": "In stock", "LAP-0002": "In stock"}),
        ("CPU", {"LAP-0001": "Ryzen 7"}),
    ])
    r = run(out("Comparison below.", comparison=cmp_))
    cells = dict(r.comparison.rows)
    assert cells["RAM"] == {"LAP-0001": "16 GB"}                 # Pro has 32GB
    assert cells["Price"] == {"LAP-0001": "₹54,990", "LAP-0002": "₹74,990"}
    assert cells["Availability"] == {"LAP-0001": "In stock"}     # Pro is out of stock
    assert cells["CPU"] == {"LAP-0001": "Ryzen 7"}
    assert r.issue_codes == ["unsupported_comparison_value"]
    assert set(r.referenced_product_ids) == {"LAP-0001", "LAP-0002"}


def test_comparison_with_unknown_or_too_few_products_is_dropped():
    r = run(out("x.", comparison=_comparison([("RAM", {"LAP-0001": "16 GB"})], ids=("LAP-0001", "LAP-0404"))))
    assert r.comparison is None and set(r.issue_codes) == {"unknown_product_id", "comparison_needs_two_products"}


def test_comparison_cell_for_a_product_outside_the_comparison_is_removed():
    r = run(out("x.", comparison=_comparison([("RAM", {"LAP-0001": "16 GB", "LAP-0003": "16 GB"})])))
    assert dict(r.comparison.rows)["RAM"] == {"LAP-0001": "16 GB"} and "unknown_product_id" in r.issue_codes


# ------------------------------------------------------------------ usability, empty catalogue, robustness

def test_answer_with_mostly_unsupported_content_is_unusable():
    r = run(out("Everything here is invented LAP-0050 and ₹1,000."))
    assert not r.usable and r.status == "repaired"


def test_half_dropped_is_still_usable_more_is_not():
    assert run(out("The Zentrik Air 14 [LAP-0001] costs ₹1. It is a thin laptop.")).usable
    assert not run(out("The Air 14 [LAP-0001] costs ₹1. It also costs ₹2. It is a thin laptop.")).usable


def test_with_no_products_any_product_reference_is_unsupported():
    r = run(out("Look at LAP-0001 for ₹54,990.", general="Choose enough RAM."), products={})
    assert not r.usable and "unknown_product_id" in r.issue_codes
    ok = run(out("Look for 16GB of RAM and an SSD for programming."), products={}, budgets=[Decimal(80000)])
    assert ok.status == "passed"


def test_follow_up_questions_with_unsupported_claims_are_removed():
    r = run(out("Fine.", follow=["Do you prefer the Air 14 [LAP-0001]?", "Do you want LAP-0777 instead?"]))
    assert r.follow_up_questions == ["Do you prefer the Air 14 [LAP-0001]?"]


def test_repaired_text_is_clean_when_validated_again():
    first = run(out("The Air 14 [LAP-0001] costs ₹1. It is in stock. The Pro [LAP-0002] is great. It is in stock."))
    again = run(out(first.answer))
    assert again.status == "passed"

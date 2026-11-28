"""Deterministic replies (no model involved). Every product fact is rendered from PostgreSQL fields,
so these texts need no verification: they are verified by construction."""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Sequence

AVAILABILITY_LABEL = {
    "in_stock": "in stock",
    "out_of_stock": "currently out of stock",
    "discontinued": "discontinued",
}
MAX_FALLBACK_PRODUCTS = 5


def inr(price: Any) -> str:
    """₹54,990 / ₹1,24,990 (Indian digit grouping); paise only when the price has them."""
    value = Decimal(str(price))
    whole = value == value.to_integral_value()
    digits = f"{abs(int(value)) if whole else abs(value):.0f}" if whole else f"{abs(value):.2f}"
    integer, _, fraction = digits.partition(".")
    if len(integer) > 3:
        head, tail = integer[:-3], integer[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        integer = ",".join(groups + [tail])
    return "₹" + integer + (f".{fraction}" if fraction else "")


def availability_label(availability: Any) -> str:
    key = str(getattr(availability, "value", availability))
    return AVAILABILITY_LABEL.get(key, key.replace("_", " "))


def fallback_answer(rows: Sequence[Any]) -> str:
    """Closest catalogue matches, listed with their database price and availability."""
    lines = ["Here are the closest matches in our catalogue:"]
    for number, row in enumerate(rows[:MAX_FALLBACK_PRODUCTS], start=1):
        lines.append(
            f"{number}. {row.brand} {row.name} [{row.product_id}]: {inr(row.price)}, {availability_label(row.availability)}."
        )
    return "\n".join(lines)


def no_results_answer(*, has_filters: bool) -> str:
    if has_filters:
        return (
            "I couldn't find any products in our catalogue that match all of your requirements. "
            "You could try a higher budget, a different brand, or fewer requirements."
        )
    return "I couldn't find any matching products in our catalogue for that request."


def no_results_follow_ups(*, has_budget: bool, has_brand: bool) -> list[str]:
    questions = []
    if has_budget:
        questions.append("Would you like to see options with a higher budget?")
    if has_brand:
        questions.append("Would you like to see other brands?")
    questions.append("Can you tell me more about what you need it for?")
    return questions[:3]


def off_topic_answer(categories: Sequence[str]) -> str:
    cats = f" (categories: {', '.join(categories)})" if categories else ""
    return (
        f"I can only help with shopping for products in our catalogue{cats}. "
        "Tell me what you're looking for and your budget, and I'll suggest options from our catalogue."
    )


def unsupported_category_answer(requested: str, categories: Sequence[str]) -> str:
    cats = ", ".join(categories) if categories else "none right now"
    return f"Our catalogue doesn't include \"{requested}\". We currently carry: {cats}."


def generic_unverified_answer() -> str:
    return (
        "I couldn't put together a reliable answer to that. "
        "Could you tell me which product type you're interested in and your budget?"
    )

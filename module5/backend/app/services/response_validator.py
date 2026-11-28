"""ResponseValidator: checks the model's structured answer against the PostgreSQL rows that were
retrieved for the request. It never trusts the model's own instruction-following.

What is verified (all against the retrieved rows, the source of truth):
  * Product IDs  - every ID the model recommends, cites in [brackets] or writes in the text must be
                   one of the retrieved products. Anything else is an invented/unretrieved product.
  * Prices       - every rupee amount in the text must equal a price of a product the sentence is
                   about (or the customer's own budget, or a difference between two prices).
  * Availability - "in stock", "out of stock", "unavailable", "discontinued" claims must match the
                   availability column of the product they are about.
  * Specifications / ratings - numbers with units (16GB, 120Hz, 10 hours, ...) and star ratings
                   must exist in the record of the product the sentence is about.
  * Comparison tables - every cell is checked against that product's record; unsupported cells are
                   removed.

Repair policy: a sentence with any unsupported claim is DROPPED (never rewritten: rewriting would
create text nobody verified). If too little survives, `usable` is False and the caller uses the
deterministic fallback built purely from database fields. A result with issues is reported as
"repaired", never as "passed".

Limits (deliberately conservative, documented in the README): this checks the claim types above.
It cannot prove that arbitrary prose is true; claims outside those types are covered by the
prompt rules, not by this validator.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping, Sequence

from app.services.context_builder import clean_specifications, format_price

logger = logging.getLogger(__name__)

_SENTENCE_SPLIT = re.compile(r"((?<=[.!?])(?<!Rs\.)\s+|\n+)")
_CLAUSE_SPLIT = re.compile(r";|\b(?:while|whereas|but|however|unlike|although|though)\b|\s[-–—]\s", re.I)
_ID_BARE_UPPER = re.compile(r"(?<![A-Za-z0-9_-])([A-Z]{2,6}-\d{3,6})(?![A-Za-z0-9_-])")
_ID_BRACKET = re.compile(r"\[\s*([A-Za-z]{2,6}-\d{1,8})\s*\]")
_AMOUNT = re.compile(
    r"(?:₹|\bRs\.?|\bINR)\s*([0-9][0-9,]*(?:\.[0-9]+)?)(?:\s*(k|lakhs?|crores?)\b)?"
    r"|([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:rupees|INR)\b",
    re.I,
)
_SUFFIX = {"k": Decimal(1000), "lakh": Decimal(100000), "lakhs": Decimal(100000), "crore": Decimal(10**7), "crores": Decimal(10**7)}
_SPEC_NUMBER = re.compile(
    r"(?<![\w.])(\d+(?:\.\d+)?)\s*-?\s*(gb|tb|mah|hz|mp|inches|inch|hours|hour|hrs|hr|days|day|kg|nits)(?![A-Za-z])", re.I
)
_RATING = re.compile(r"(\d(?:\.\d{1,2})?)\s*(?:/\s*5|out of 5|stars?)\b|\b(?:rated|rating of|rating:)\s*(\d(?:\.\d{1,2})?)", re.I)
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_NEG_AVAIL = re.compile(
    r"\b(?:out of stock|sold out|unavailable|not available|not in stock|isn'?t available|isn'?t in stock|"
    r"not currently available|currently unavailable)\b",
    re.I,
)
_NOT_DISCONTINUED = re.compile(r"\b(?:not|isn'?t|hasn'?t been|has not been)\s+(?:been\s+)?discontinued\b", re.I)
_DISCONTINUED = re.compile(r"\bdiscontinued\b", re.I)
_POS_AVAIL = re.compile(
    r"\bin stock\b|\bready to ship\b|\b(?:is|are|currently|now|immediately)\s+available\b(?!\s+(?:in|with|as|from|on)\b)",
    re.I,
)

MAX_DROPPED_FRACTION = 0.5


@dataclass(frozen=True)
class ValidationIssue:
    code: str  # unknown_product_id | price_mismatch | availability_mismatch | unsupported_specification | ...
    product_id: str | None = None


@dataclass(frozen=True)
class ValidatedComparison:
    product_ids: list[str]
    summary: str
    rows: list[tuple[str, dict[str, str]]]  # (attribute, {product_id: value})


@dataclass
class ValidatedOutput:
    answer: str
    general_advice: str | None
    recommended_product_ids: list[str]
    referenced_product_ids: list[str]
    comparison: ValidatedComparison | None
    follow_up_questions: list[str]
    missing_information: list[str]
    issues: list[ValidationIssue] = field(default_factory=list)
    sentences_total: int = 0
    sentences_dropped: int = 0

    @property
    def status(self) -> str:
        return "repaired" if self.issues else "passed"

    @property
    def usable(self) -> bool:
        if not self.answer.strip():
            return False
        return self.sentences_dropped <= self.sentences_total * MAX_DROPPED_FRACTION

    @property
    def issue_codes(self) -> list[str]:
        return sorted({i.code for i in self.issues})


# ---------------------------------------------------------------------------- helpers


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _numbers(text: str) -> set[Decimal]:
    out: set[Decimal] = set()
    for raw in _NUMBER.findall(text):
        try:
            out.add(Decimal(raw.replace(",", "")).normalize())
        except InvalidOperation:
            continue
    return out


def _status(row: Any) -> str:
    return str(getattr(row.availability, "value", row.availability))


def _record_text(row: Any) -> str:
    specs = clean_specifications(getattr(row, "specifications", None), limit=1000)
    parts = [row.name, row.brand, row.category, getattr(row, "description", "") or ""]
    parts += [f for f in (getattr(row, "features", None) or []) if isinstance(f, str)]
    parts += [f"{k} {v}" for k, v in specs.items()]
    parts.append(format_price(row.price))
    rating = getattr(row, "rating", None)
    if rating is not None:
        parts.append(str(rating))
    return " ".join(str(p) for p in parts)


def _unit_candidates(value: Decimal, unit: str) -> set[Decimal]:
    unit = unit.lower()
    out = {value.normalize()}
    if unit == "tb":
        out.add((value * 1024).normalize())
    if unit == "gb":
        out.add((value / 1024).normalize())
    return out


def availability_claim_ok(text: str, availability: str) -> bool | None:
    """True/False if `text` makes an availability claim that matches/contradicts `availability`;
    None if it makes no availability claim."""
    claims = _availability_claims(text)
    if not claims:
        return None
    return all(_claim_matches(c, availability) for c in claims)


def _availability_claims(text: str) -> set[str]:
    claims: set[str] = set()
    work = text
    if _NEG_AVAIL.search(work):
        claims.add("negative")
        work = _NEG_AVAIL.sub(" ", work)
    work = _NOT_DISCONTINUED.sub(" ", work)  # "not discontinued": not a discontinued claim
    if _DISCONTINUED.search(work):
        claims.add("discontinued")
    if _POS_AVAIL.search(work):
        claims.add("positive")
    return claims


def _claim_matches(claim: str, availability: str) -> bool:
    if claim == "positive":
        return availability == "in_stock"
    if claim == "negative":
        return availability in {"out_of_stock", "discontinued"}
    return availability == "discontinued"


class _Index:
    """Per-request lookup: how to recognise each retrieved product inside a sentence."""

    def __init__(self, products: Mapping[str, Any]) -> None:
        self.products = products
        self.numbers = {pid: _numbers(_record_text(row)) for pid, row in products.items()}
        self.prices = {pid: Decimal(format_price(row.price)) for pid, row in products.items()}
        self.record_norm = {pid: _norm(_record_text(row)) for pid, row in products.items()}
        labels: dict[str, list[str]] = {}
        for pid, row in products.items():
            for label in (f"{row.brand} {row.name}", str(row.name)):
                label = " ".join(label.lower().split())
                if len(label) >= 3:
                    labels.setdefault(label, [])
                    if pid not in labels[label]:
                        labels[label].append(pid)
        # Longest first, so "Air 14 Pro" is claimed before "Air 14" can match inside it.
        self.labels = sorted(labels.items(), key=lambda kv: -len(kv[0]))
        ids = sorted(products, key=len, reverse=True)
        self.id_pattern = (
            re.compile(r"(?<![A-Za-z0-9_-])(" + "|".join(re.escape(i) for i in ids) + r")(?![A-Za-z0-9_-])", re.I)
            if ids
            else None
        )
        self.patterns = {
            label: re.compile(r"(?<![a-z0-9])" + re.escape(label) + r"(?![a-z0-9])") for label, _ in self.labels
        }

    def mentions(self, text: str) -> set[str]:
        found = {m.upper() for m in self.id_pattern.findall(text)} if self.id_pattern else set()
        found = {pid for pid in found if pid in self.products}
        work = " ".join(text.lower().split())
        for label, ids in self.labels:
            pattern = self.patterns[label]
            if pattern.search(work):
                found.update(ids)
                work = pattern.sub(" ", work)
        return found

    def unknown_ids(self, text: str) -> set[str]:
        cited = {m.upper() for m in _ID_BRACKET.findall(text)} | {m for m in _ID_BARE_UPPER.findall(text)}
        return {c for c in cited if c not in self.products}


@dataclass
class _TextResult:
    text: str
    issues: list[ValidationIssue]
    total: int
    dropped: int
    mentioned: list[str]


class ResponseValidator:
    def validate(
        self,
        output: Any,
        products: Mapping[str, Any],
        *,
        budgets: Sequence[Decimal | None] = (),
    ) -> ValidatedOutput:
        """`output` needs: answer, general_advice, recommended_product_ids, comparison,
        follow_up_questions, missing_information (the RAG schema provides them)."""
        index = _Index(products)
        budget_values = {Decimal(str(b)).quantize(Decimal("0.01")) for b in budgets if b is not None}
        issues: list[ValidationIssue] = []

        recommended: list[str] = []
        for raw_id in getattr(output, "recommended_product_ids", None) or []:
            pid = str(raw_id).strip().upper()
            if pid in products:
                if pid not in recommended:
                    recommended.append(pid)
            else:
                issues.append(ValidationIssue("unknown_product_id", pid))

        answer = self._check_text(output.answer, index, budget_values, strict_specs=True)
        issues += answer.issues
        advice_text: str | None = None
        mentioned = list(answer.mentioned)
        advice_total = advice_dropped = 0
        if getattr(output, "general_advice", None):
            advice = self._check_text(output.general_advice, index, budget_values, strict_specs=False)
            issues += advice.issues
            advice_text = advice.text or None
            advice_total, advice_dropped = advice.total, advice.dropped

        comparison = self._check_comparison(getattr(output, "comparison", None), index, budget_values, issues)
        follow_ups = self._clean_items(getattr(output, "follow_up_questions", None), index, budget_values, issues)
        missing = self._clean_items(getattr(output, "missing_information", None), index, budget_values, issues)

        referenced = set(recommended) | set(mentioned)
        if comparison:
            referenced |= set(comparison.product_ids)
        ordered = [pid for pid in products if pid in referenced]  # retrieval (relevance) order

        result = ValidatedOutput(
            answer=answer.text,
            general_advice=advice_text,
            recommended_product_ids=[p for p in products if p in set(recommended)],
            referenced_product_ids=ordered,
            comparison=comparison,
            follow_up_questions=follow_ups,
            missing_information=missing,
            issues=issues,
            sentences_total=answer.total + advice_total,
            sentences_dropped=answer.dropped + advice_dropped,
        )
        return result

    # ------------------------------------------------------------------ text

    def _check_text(self, text: str, index: _Index, budgets: set[Decimal], *, strict_specs: bool) -> _TextResult:
        pieces = _SENTENCE_SPLIT.split(text or "")
        sentences = pieces[0::2]
        separators = pieces[1::2] + [""]
        kept: list[str] = []
        issues: list[ValidationIssue] = []
        mentioned: list[str] = []
        inherited: set[str] = set()
        total = dropped = 0
        for sentence, separator in zip(sentences, separators):
            body = sentence.strip()
            if not body:
                continue
            total += 1
            problems, clause_sets = self._sentence_problems(body, index, budgets, inherited, strict_specs)
            if problems:
                dropped += 1
                issues += problems
                continue
            kept.append(sentence + separator)
            for pid in index.mentions(body):
                if pid not in mentioned:
                    mentioned.append(pid)
            non_empty = [s for s in clause_sets if s]
            if non_empty:
                inherited = non_empty[-1]
        return _TextResult("".join(kept).strip(), issues, total, dropped, mentioned)

    def _sentence_problems(
        self, sentence: str, index: _Index, budgets: set[Decimal], inherited: set[str], strict_specs: bool
    ) -> tuple[list[ValidationIssue], list[set[str]]]:
        problems: list[ValidationIssue] = []
        for pid in sorted(index.unknown_ids(sentence)):
            problems.append(ValidationIssue("unknown_product_id", pid))

        mentioned = index.mentions(sentence)
        scope = mentioned or inherited

        # --- prices
        amounts = list(_amounts(sentence))
        if amounts:
            allowed = {index.prices[p] for p in scope} if scope else set(index.prices.values())
            all_prices = list(index.prices.values())
            diffs = {abs(a - b) for a in all_prices for b in all_prices if a != b}
            ok_values = allowed | budgets | diffs
            for value, approximate in amounts:
                if not _amount_ok(value, approximate, ok_values):
                    problems.append(ValidationIssue("price_mismatch", next(iter(sorted(scope)), None) if len(scope) == 1 else None))

        # --- availability, clause by clause so "A is in stock while B is out of stock" is attributed correctly
        clause_sets: list[set[str]] = []
        carry = inherited
        for clause in _CLAUSE_SPLIT.split(sentence):
            clause_mentions = index.mentions(clause)
            clause_sets.append(clause_mentions)
            claims = _availability_claims(clause)
            if not claims:
                if clause_mentions:
                    carry = clause_mentions
                continue
            targets = clause_mentions or carry
            if targets:
                for pid in sorted(targets):
                    if not all(_claim_matches(c, _status(index.products[pid])) for c in claims):
                        problems.append(ValidationIssue("availability_mismatch", pid))
            else:  # no product to attach the claim to: it must at least be true of something retrieved
                statuses = {_status(r) for r in index.products.values()}
                if not any(all(_claim_matches(c, s) for c in claims) for s in statuses):
                    problems.append(ValidationIssue("availability_mismatch"))
            if clause_mentions:
                carry = clause_mentions

        # --- specification numbers and ratings
        # With no retrieved products (general advice) there is no record to compare numbers against.
        check_specs = (strict_specs or bool(mentioned)) and bool(index.products)
        if check_specs:
            pool = scope or set(index.products)
            known = set().union(*(index.numbers[p] for p in pool)) if pool else set()
            for raw, unit in _SPEC_NUMBER.findall(sentence):
                if not (_unit_candidates(Decimal(raw), unit) & known):
                    problems.append(ValidationIssue("unsupported_specification", next(iter(sorted(scope)), None) if len(scope) == 1 else None))
        if check_specs:
            for match in _RATING.finditer(sentence):
                claimed = Decimal(match.group(1) or match.group(2))
                pool = scope or set(index.products)
                ratings = [Decimal(str(index.products[p].rating)) for p in pool if getattr(index.products[p], "rating", None) is not None]
                if not any(abs(claimed - r) <= Decimal("0.051") for r in ratings):
                    problems.append(ValidationIssue("unsupported_rating", next(iter(sorted(scope)), None) if len(scope) == 1 else None))
        return problems, clause_sets

    def _clean_items(
        self, items: Iterable[str] | None, index: _Index, budgets: set[Decimal], issues: list[ValidationIssue]
    ) -> list[str]:
        out: list[str] = []
        for item in items or []:
            if not isinstance(item, str) or not item.strip():
                continue
            result = self._check_text(item, index, budgets, strict_specs=False)
            issues += result.issues
            if result.text and result.dropped == 0:
                out.append(result.text)
        return out

    # ------------------------------------------------------------------ comparison

    def _check_comparison(
        self, comparison: Any, index: _Index, budgets: set[Decimal], issues: list[ValidationIssue]
    ) -> ValidatedComparison | None:
        if comparison is None:
            return None
        ids: list[str] = []
        for raw in getattr(comparison, "product_ids", None) or []:
            pid = str(raw).strip().upper()
            if pid in index.products:
                if pid not in ids:
                    ids.append(pid)
            else:
                issues.append(ValidationIssue("unknown_product_id", pid))
        if len(ids) < 2:
            issues.append(ValidationIssue("comparison_needs_two_products"))
            return None
        rows: list[tuple[str, dict[str, str]]] = []
        for row in getattr(comparison, "rows", None) or []:
            attribute = " ".join(str(getattr(row, "attribute", "")).split())
            cells: dict[str, str] = {}
            for raw_pid, value in (getattr(row, "values", None) or {}).items():
                pid = str(raw_pid).strip().upper()
                if pid not in ids:
                    issues.append(ValidationIssue("unknown_product_id", pid))
                    continue
                if self._cell_supported(str(value), index, pid):
                    cells[pid] = " ".join(str(value).split())
                else:
                    issues.append(ValidationIssue("unsupported_comparison_value", pid))
            if attribute and cells:
                rows.append((attribute, cells))
        summary = self._check_text(getattr(comparison, "summary", "") or "", index, budgets, strict_specs=True)
        issues += summary.issues
        return ValidatedComparison(ids, summary.text, rows)

    @staticmethod
    def _cell_supported(value: str, index: _Index, pid: str) -> bool:
        value = value.strip()
        if not value:
            return False
        verdict = availability_claim_ok(value, _status(index.products[pid]))
        if verdict is not None:
            return verdict
        figures = _numbers(value)
        if figures:
            known = index.numbers[pid]
            units = {u.lower() for _, u in _SPEC_NUMBER.findall(value)}
            for fig in figures:
                candidates = {fig}
                if "tb" in units:
                    candidates.add((fig * 1024).normalize())
                if "gb" in units:
                    candidates.add((fig / 1024).normalize())
                if not candidates & known:
                    return False
            return True
        norm = _norm(value)
        return bool(norm) and norm in index.record_norm[pid]


def _amounts(text: str) -> Iterable[tuple[Decimal, bool]]:
    for match in _AMOUNT.finditer(text):
        raw = (match.group(1) or match.group(3) or "").replace(",", "")
        try:
            value = Decimal(raw)
        except InvalidOperation:
            continue
        suffix = (match.group(2) or "").lower()
        if suffix:
            yield value * _SUFFIX[suffix], True  # "55k" is an approximation
        else:
            yield value, False


def _amount_ok(value: Decimal, approximate: bool, allowed: set[Decimal]) -> bool:
    for known in allowed:
        if value == known:
            return True
        if approximate and known and abs(value - known) <= known * Decimal("0.01"):
            return True
    return False

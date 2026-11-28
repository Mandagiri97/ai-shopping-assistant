"""Regression tests: no `extra=` key may collide with a reserved LogRecord attribute.

Python raises KeyError("Attempt to overwrite 'created' in LogRecord") when a log call is
actually emitted with such a key, so the bug only shows when the logger level is enabled.
"""
import ast
import io
import json
import logging
from pathlib import Path

import pytest

from app.catalogue import build_catalogue_records
from app.core.logging import JsonFormatter, RequestIDFilter
from app.services.catalogue_seeder import CatalogueSeeder, to_product_create
from tests.fakes import FakeProductRepository

APP_DIR = Path(__file__).resolve().parents[2] / "app"
SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"

# Everything logging itself would refuse (LogRecord attributes plus "message"/"asctime").
RESERVED = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime"}


def _extra_keys(path: Path) -> list[tuple[str, int, str]]:
    """(file, line, key) for every string-literal key in a logging call's extra={...}."""
    found = []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for kw in node.keywords:
            if kw.arg == "extra" and isinstance(kw.value, ast.Dict):
                for key in kw.value.keys:
                    if isinstance(key, ast.Constant) and isinstance(key.value, str):
                        found.append((path.name, key.lineno, key.value))
    return found


def test_no_extra_key_in_the_codebase_is_a_reserved_logrecord_attribute():
    files = [*APP_DIR.rglob("*.py"), *SCRIPTS_DIR.rglob("*.py")]
    keys = [item for f in files for item in _extra_keys(f)]
    assert keys, "scanner found no extra= keys; the scan itself is broken"
    clashes = [k for k in keys if k[2] in RESERVED]
    assert clashes == []


def test_the_underlying_python_restriction_is_real():
    logger = logging.getLogger("test.reserved.demo")
    logger.setLevel(logging.INFO)
    with pytest.raises(KeyError):
        logger.info("x", extra={"created": 1})


async def test_seeding_logs_without_error_and_reports_created_count(caplog):
    repo = FakeProductRepository()
    products = [to_product_create(r) for r in build_catalogue_records()]
    with caplog.at_level(logging.INFO, logger="app.services.catalogue_seeder"):
        await CatalogueSeeder(repo).seed(products)

    records = [r for r in caplog.records if r.getMessage() == "catalogue_seeded"]
    assert len(records) == 1
    record = records[0]
    assert (record.created_count, record.updated, record.unchanged) == (150, 0, 0)
    assert record.dry_run is False


async def test_seeding_log_line_is_valid_json_with_created_count():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RequestIDFilter())
    logger = logging.getLogger("app.services.catalogue_seeder")
    old = (logger.handlers, logger.level, logger.propagate)
    logger.handlers, logger.propagate = [handler], False
    logger.setLevel(logging.INFO)
    try:
        products = [to_product_create(r) for r in build_catalogue_records()]
        await CatalogueSeeder(FakeProductRepository()).seed(products, dry_run=True)
    finally:
        logger.handlers, logger.level, logger.propagate = old[0], old[1], old[2]

    data = json.loads(stream.getvalue())
    assert data["message"] == "catalogue_seeded"
    assert data["created_count"] == 150
    assert data["dry_run"] is True
    assert isinstance(data["timestamp"], str)  # the formatter's own timestamp is untouched

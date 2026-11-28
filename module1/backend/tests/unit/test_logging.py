import io
import json
import logging

from app.core.context import request_id_ctx
from app.core.logging import JsonFormatter, RequestIDFilter, configure_logging


def _logger_with_stream(name: str) -> tuple[logging.Logger, io.StringIO]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RequestIDFilter())
    logger = logging.getLogger(name)
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger, stream


def test_json_log_contains_request_id_and_extra_fields():
    logger, stream = _logger_with_stream("test.json.basic")
    token = request_id_ctx.set("req-123")
    try:
        logger.info("hello", extra={"product_id": "P1"})
    finally:
        request_id_ctx.reset(token)
    data = json.loads(stream.getvalue())
    assert data["message"] == "hello"
    assert data["level"] == "INFO"
    assert data["request_id"] == "req-123"
    assert data["product_id"] == "P1"
    assert data["timestamp"].endswith("+00:00")


def test_request_id_defaults_to_dash_outside_a_request():
    logger, stream = _logger_with_stream("test.json.default")
    logger.info("startup")
    assert json.loads(stream.getvalue())["request_id"] == "-"


def test_exceptions_are_included_in_json_logs():
    logger, stream = _logger_with_stream("test.json.exc")
    try:
        raise ValueError("boom")
    except ValueError:
        logger.exception("failed")
    data = json.loads(stream.getvalue())
    assert "ValueError: boom" in data["exception"]


def test_configure_logging_is_idempotent():
    configure_logging("INFO", "json")
    configure_logging("INFO", "console")
    ours = [h for h in logging.getLogger().handlers if getattr(h, "_app_handler", False)]
    assert len(ours) == 1


def test_uvicorn_color_message_is_not_exported():
    logger, stream = _logger_with_stream("test.json.color")
    logger.info("Started", extra={"color_message": "\x1b[36mStarted\x1b[0m"})
    assert "color_message" not in json.loads(stream.getvalue())

"""Structured logging keeps exception details without leaking credentials."""

from __future__ import annotations

import io
import json

import structlog

from app.core.logging import configure_logging, get_logger


def test_exception_logging_includes_traceback_and_redacts_secrets() -> None:
    stream = io.StringIO()
    configure_logging(
        logger_factory=structlog.PrintLoggerFactory(file=stream),
    )
    logger = get_logger("tests.exception-logging")

    try:
        raise RuntimeError("provider failed with Bearer secret-token")
    except RuntimeError:
        logger.exception("job_handler_failed", api_key="secret-key")

    payload = json.loads(stream.getvalue())
    assert payload["event"] == "job_handler_failed"
    assert payload["api_key"] == "***"
    assert "Traceback (most recent call last)" in payload["exception"]
    assert "RuntimeError" in payload["exception"]
    assert "Bearer ***" in payload["exception"]
    assert "Bearer secret-token" not in payload["exception"]

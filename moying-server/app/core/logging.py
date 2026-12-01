"""结构化日志和敏感字段脱敏。"""

from __future__ import annotations

import logging
import re
from collections.abc import MutableMapping
from typing import Any

import structlog

_SENSITIVE_KEY = re.compile(
    r"(password|passwd|token|api[_-]?key|secret|authorization|cookie|credential|encryption[_-]?key)",
    re.IGNORECASE,
)
_BEARER = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+", re.IGNORECASE)


def redact_value(value: Any) -> Any:
    """递归脱敏日志字段；不改变业务对象本身。"""
    if isinstance(value, MutableMapping):
        return {
            key: ("***" if _SENSITIVE_KEY.search(str(key)) else redact_value(item))
            for key, item in value.items()
        }
    if isinstance(value, list | tuple | set):
        return [redact_value(item) for item in value]
    if isinstance(value, str):
        return _BEARER.sub(r"\1***", value)
    return value


def _redaction_processor(
    _logger: Any,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    return redact_value(dict(event_dict))


def configure_logging(
    level: int = logging.INFO,
    *,
    logger_factory: Any = None,
) -> None:
    """配置标准库与 structlog 的 JSON 输出。"""
    logging.basicConfig(level=level, format="%(message)s")
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            _redaction_processor,
            structlog.processors.JSONRenderer(ensure_ascii=False),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=logger_factory or structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)

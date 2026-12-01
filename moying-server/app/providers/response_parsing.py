"""Reusable JSON response extraction for declarative HTTP providers."""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.core.safe_http import SafeHttpResponse
from app.providers.generic_config import ProtocolConfigError, extract_json_path

_JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def error_code(status_code: int) -> str:
    if status_code == 429:
        return ErrorCode.PROVIDER_RATE_LIMITED
    if status_code >= 500:
        return ErrorCode.PROVIDER_TASK_FAILED
    if status_code in {401, 403}:
        return ErrorCode.PROVIDER_AUTH_FAILED
    if status_code == 404:
        return ErrorCode.PROVIDER_BASE_URL_INVALID
    return ErrorCode.MODEL_CONFIG_INVALID


def error_status(status_code: int) -> int:
    if status_code == 429:
        return 429
    if status_code >= 500:
        return 502
    return 422


def content_type(response: SafeHttpResponse) -> str:
    for key, value in response.headers.items():
        if key.lower() == "content-type":
            return value.split(";")[0].strip().lower()
    return ""


def parse_json(content: bytes) -> Any:
    try:
        return json.loads(content)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise AppError(
            502,
            ErrorCode.AI_OUTPUT_INVALID,
            "自定义接口未返回有效 JSON",
        ) from exc


def parse_content(
    content: Any,
    *,
    finish_reason: str | None = None,
) -> dict[str, Any]:
    normalized_finish_reason = (finish_reason or "").strip().lower()
    if normalized_finish_reason in {"content_filter", "content_filtered", "safety"}:
        provider_message = content.strip()[:500] if isinstance(content, str) else None
        raise AppError(
            502,
            ErrorCode.PROVIDER_CONTENT_FILTERED,
            "模型供应商安全策略拒绝了本次请求，请调整剧本中的敏感内容后重试",
            details={
                "finish_reason": finish_reason,
                "provider_message": provider_message,
            },
        )
    if isinstance(content, dict):
        return content
    if not isinstance(content, str) or not content.strip():
        raise AppError(
            502,
            ErrorCode.AI_OUTPUT_INVALID,
            "自定义接口响应中的模型输出为空",
        )
    candidate = content.strip()
    fenced = _JSON_FENCE.fullmatch(candidate)
    if fenced:
        candidate = fenced.group(1).strip()
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        decoder = json.JSONDecoder()
        parsed = None
        for index, character in enumerate(candidate):
            if character != "{":
                continue
            try:
                extracted, _end = decoder.raw_decode(candidate[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(extracted, dict):
                parsed = extracted
                break
        if parsed is not None:
            return parsed
        message = (
            "模型输出因长度上限被截断，未形成有效 JSON"
            if finish_reason == "length"
            else "自定义接口返回的模型内容不是有效 JSON"
        )
        raise AppError(
            502,
            ErrorCode.AI_OUTPUT_INVALID,
            message,
            details={
                "content_length": len(content),
                "finish_reason": finish_reason,
            },
            retryable=True,
        ) from exc
    if not isinstance(parsed, dict):
        raise AppError(
            502,
            ErrorCode.AI_OUTPUT_INVALID,
            "自定义接口返回的模型 JSON 顶层必须是对象",
            details={"finish_reason": finish_reason},
            retryable=True,
        )
    return parsed


def optional_int(payload: Any, path: str | None) -> int | None:
    if not path:
        return None
    value = extract_json_path(payload, path)
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def optional_decimal(payload: Any, path: str | None) -> Decimal | None:
    if not path:
        return None
    value = extract_json_path(payload, path)
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def optional_string(payload: Any, path: str | None) -> str | None:
    if not path:
        return None
    value = extract_json_path(payload, path)
    return str(value) if value is not None else None


def required_json_path(payload: Any, path: str, message: str) -> Any:
    try:
        return extract_json_path(payload, path, required=True)
    except ProtocolConfigError as exc:
        raise AppError(
            502,
            ErrorCode.AI_OUTPUT_INVALID,
            message,
            details={"response_path": path},
        ) from exc

"""Declarative protocol configuration for user-defined HTTP model APIs."""

from __future__ import annotations

import copy
import json
import re
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import Settings
from app.core.constants import ModelType
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.core.safe_http import resolve_safe_url

HttpMethod = Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
AuthType = Literal["NONE", "BEARER", "HEADER", "QUERY"]
MediaSource = Literal[
    "first_frame",
    "last_frame",
    "reference_images",
    "reference_videos",
    "reference_audios",
    "reference_media",
]
MediaOperation = Literal["set", "append", "append_each", "set_array", "merge"]

_HEADER_NAME = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
_PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")


class ProtocolConfigError(ValueError):
    """The declarative protocol is incomplete or cannot be safely executed."""


class GenericAuthConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: AuthType = "BEARER"
    header_name: str = Field(default="Authorization", min_length=1, max_length=128)
    prefix: str = Field(default="Bearer ", max_length=64)
    query_param: str = Field(default="api_key", min_length=1, max_length=128)

    @field_validator("header_name", "query_param")
    @classmethod
    def validate_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or not _HEADER_NAME.fullmatch(normalized):
            raise ValueError("鉴权字段名格式无效")
        return normalized

    @field_validator("prefix")
    @classmethod
    def normalize_prefix(cls, value: str) -> str:
        return value.replace("\r", "").replace("\n", "")


class GenericTestConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str | None = Field(default=None, max_length=4096)
    method: HttpMethod | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    body: Any = None
    auth: GenericAuthConfig | None = None
    accepted_statuses: list[int] = Field(
        default_factory=lambda: [200, 201, 202, 204, 400, 405, 422],
    )

    @field_validator("accepted_statuses")
    @classmethod
    def validate_statuses(cls, values: list[int]) -> list[int]:
        if not values or any(value < 100 or value > 599 for value in values):
            raise ValueError("测试状态码必须在 100 到 599 之间")
        return sorted(set(values))


class GenericResponseMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_path: str | None = Field(default=None, max_length=512)
    finish_reason_path: str | None = Field(default=None, max_length=512)
    input_tokens_path: str | None = Field(default=None, max_length=512)
    output_tokens_path: str | None = Field(default=None, max_length=512)
    request_id_path: str | None = Field(default=None, max_length=512)
    model_name_path: str | None = Field(default=None, max_length=512)
    cost_path: str | None = Field(default=None, max_length=512)
    currency_path: str | None = Field(default=None, max_length=512)
    image_url_path: str | None = Field(default=None, max_length=512)
    image_base64_path: str | None = Field(default=None, max_length=512)
    mime_type_path: str | None = Field(default=None, max_length=512)
    error_message_path: str | None = Field(default=None, max_length=512)
    download_with_auth: bool = False
    download_headers: dict[str, str] = Field(default_factory=dict)
    default_mime_type: str = Field(default="image/png", min_length=1, max_length=128)

    @field_validator(
        "content_path",
        "finish_reason_path",
        "input_tokens_path",
        "output_tokens_path",
        "request_id_path",
        "model_name_path",
        "cost_path",
        "currency_path",
        "image_url_path",
        "image_base64_path",
        "mime_type_path",
        "error_message_path",
    )
    @classmethod
    def normalize_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if normalized.startswith("$."):
            normalized = normalized[2:]
        elif normalized == "$":
            normalized = ""
        return normalized or None

    @field_validator("download_headers")
    @classmethod
    def validate_download_headers(cls, value: dict[str, str]) -> dict[str, str]:
        return _validate_headers(value)


DEFAULT_STATUS_MAPPING = {
    "queued": "QUEUED",
    "pending": "QUEUED",
    "submitted": "SUBMITTED",
    "processing": "RUNNING",
    "in_progress": "RUNNING",
    "running": "RUNNING",
    "completed": "SUCCEEDED",
    "succeeded": "SUCCEEDED",
    "success": "SUCCEEDED",
    "failed": "FAILED",
    "failure": "FAILED",
    "error": "FAILED",
    "cancelled": "CANCELLED",
    "canceled": "CANCELLED",
}


class GenericVideoConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submit_url: str | None = Field(default=None, max_length=4096)
    query_url: str = Field(min_length=1, max_length=4096)
    query_method: HttpMethod = "GET"
    query_request_template: Any = None
    query_auth: GenericAuthConfig | None = None
    query_headers: dict[str, str] = Field(default_factory=dict)
    task_id_path: str = Field(default="id", min_length=1, max_length=512)
    status_path: str = Field(default="status", min_length=1, max_length=512)
    result_url_path: str | None = Field(default=None, max_length=512)
    error_message_path: str | None = Field(default="error.message", max_length=512)
    status_mapping: dict[str, str] = Field(
        default_factory=lambda: dict(DEFAULT_STATUS_MAPPING),
    )
    supported_durations: list[Decimal] = Field(default_factory=list)
    max_duration_sec: Decimal | None = Field(default=None, gt=0)
    max_reference_media: int | None = Field(default=None, ge=0, le=50)
    download_with_auth: bool = False
    download_headers: dict[str, str] = Field(default_factory=dict)

    @field_validator("task_id_path", "status_path")
    @classmethod
    def normalize_required_path(cls, value: str) -> str:
        normalized = value.strip()
        if normalized.startswith("$."):
            normalized = normalized[2:]
        elif normalized == "$":
            normalized = ""
        if not normalized:
            raise ValueError("JSON 路径不能为空")
        return normalized

    @field_validator("result_url_path", "error_message_path")
    @classmethod
    def normalize_optional_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if normalized.startswith("$."):
            normalized = normalized[2:]
        return normalized or None

    @field_validator("query_headers", "download_headers")
    @classmethod
    def validate_video_headers(cls, value: dict[str, str]) -> dict[str, str]:
        return _validate_headers(value)

    @field_validator("status_mapping")
    @classmethod
    def normalize_status_mapping(cls, value: dict[str, str]) -> dict[str, str]:
        normalized: dict[str, str] = {}
        for key, mapped in value.items():
            normalized_key = str(key).strip().lower()
            normalized_value = str(mapped).strip().upper()
            if normalized_key and normalized_value:
                normalized[normalized_key] = normalized_value
        return normalized or dict(DEFAULT_STATUS_MAPPING)

    @field_validator("supported_durations")
    @classmethod
    def normalize_durations(cls, values: list[Decimal]) -> list[Decimal]:
        return sorted({Decimal(str(value)) for value in values if Decimal(str(value)) > 0})

    def duration_values(self) -> tuple[Decimal, ...]:
        return tuple(self.supported_durations)

    def maximum_duration(self) -> Decimal | None:
        if self.max_duration_sec is not None:
            return self.max_duration_sec
        return max(self.supported_durations) if self.supported_durations else None

    def validate_duration(self, duration_sec: Decimal, model_name: str) -> None:
        maximum = self.maximum_duration()
        if self.supported_durations and duration_sec not in self.supported_durations:
            raise AppError(
                422,
                ErrorCode.VIDEO_DURATION_UNSUPPORTED,
                f"当前模型最多支持单镜头时长 {float(maximum):g} 秒，"
                f"当前镜头时长为 {float(duration_sec):g} 秒",
                details={
                    "model_name": model_name,
                    "duration_sec": float(duration_sec),
                    "max_duration_sec": float(maximum) if maximum is not None else None,
                    "supported_durations": [float(item) for item in self.supported_durations],
                },
            )
        if maximum is not None and duration_sec > maximum:
            raise AppError(
                422,
                ErrorCode.VIDEO_DURATION_UNSUPPORTED,
                f"当前模型最多支持单镜头时长 {float(maximum):g} 秒，"
                f"当前镜头时长为 {float(duration_sec):g} 秒",
                details={
                    "model_name": model_name,
                    "duration_sec": float(duration_sec),
                    "max_duration_sec": float(maximum),
                    "supported_durations": [float(item) for item in self.supported_durations],
                },
            )


class GenericMediaMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: MediaSource
    target_path: str = Field(min_length=1, max_length=512)
    operation: MediaOperation
    item_template: Any = None
    value_template: Any = None
    max_items: int | None = Field(default=None, ge=1, le=100)

    @field_validator("target_path")
    @classmethod
    def normalize_target_path(cls, value: str) -> str:
        normalized = value.strip()
        if normalized.startswith("$."):
            normalized = normalized[2:]
        if not normalized:
            raise ValueError("媒体目标路径不能为空")
        return normalized

    def model_post_init(self, _context: Any) -> None:
        if self.operation == "set" and self.value_template is None:
            raise ValueError("set 操作必须配置 value_template")
        if self.operation in {"append", "append_each", "set_array", "merge"}:
            if self.item_template is None:
                raise ValueError(f"{self.operation} 操作必须配置 item_template")


class GenericProtocolConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    endpoint_url: str = Field(min_length=1, max_length=4096)
    method: HttpMethod = "POST"
    auth: GenericAuthConfig = Field(default_factory=GenericAuthConfig)
    headers: dict[str, str] = Field(default_factory=dict)
    request_template: Any = Field(default_factory=dict)
    response_mapping: GenericResponseMapping = Field(
        default_factory=GenericResponseMapping,
    )
    test: GenericTestConfig | None = None
    video: GenericVideoConfig | None = None
    media_mappings: list[GenericMediaMapping] = Field(default_factory=list)

    @field_validator("endpoint_url")
    @classmethod
    def validate_endpoint_url(cls, value: str) -> str:
        return _validate_http_url(value)

    @field_validator("headers")
    @classmethod
    def validate_headers(cls, value: dict[str, str]) -> dict[str, str]:
        return _validate_headers(value)

    def validate_for_model_type(self, model_type: ModelType) -> None:
        if model_type == ModelType.LLM and not self.response_mapping.content_path:
            raise ProtocolConfigError("语言模型必须配置 response_mapping.content_path")
        if model_type == ModelType.IMAGE and not (
            self.response_mapping.image_url_path or self.response_mapping.image_base64_path
        ):
            raise ProtocolConfigError("图片模型必须配置 image_url_path 或 image_base64_path")
        if model_type == ModelType.VIDEO:
            if self.video is None:
                raise ProtocolConfigError("视频模型必须配置 video 协议")
            if self.video.query_auth is not None:
                _validate_auth(self.video.query_auth)

    def submit_url(self) -> str:
        if self.video and self.video.submit_url:
            return self.video.submit_url
        return self.endpoint_url


def parse_protocol_config(
    payload: dict[str, Any] | GenericProtocolConfig | None,
    model_type: ModelType,
) -> GenericProtocolConfig:
    if payload is None:
        raise ProtocolConfigError("自定义 HTTP 模型必须配置协议参数")
    try:
        protocol = (
            payload
            if isinstance(payload, GenericProtocolConfig)
            else GenericProtocolConfig.model_validate(payload)
        )
        protocol.validate_for_model_type(model_type)
    except ProtocolConfigError:
        raise
    except Exception as exc:
        raise ProtocolConfigError(f"协议配置无效: {exc}") from exc
    return protocol


async def validate_protocol_urls(
    protocol: GenericProtocolConfig,
    settings: Settings,
    *,
    model_name: str,
) -> None:
    context = _default_template_context(model_name)
    candidates = {protocol.endpoint_url, protocol.submit_url()}
    if protocol.test and protocol.test.url:
        candidates.add(protocol.test.url)
    if protocol.video:
        candidates.add(protocol.video.query_url)
    for template in candidates:
        try:
            rendered = render_template(template, context)
        except ProtocolConfigError as exc:
            raise ProtocolConfigError(str(exc)) from exc
        if not isinstance(rendered, str):
            raise ProtocolConfigError("URL 模板必须渲染为字符串")
        await resolve_safe_url(rendered, settings, require_base_url=False)


def render_template(value: Any, variables: dict[str, Any]) -> Any:
    if isinstance(value, str):
        matches = list(_PLACEHOLDER.finditer(value))
        if len(matches) == 1 and matches[0].group(0) == value:
            return copy.deepcopy(_lookup_variable(matches[0].group(1), variables))
        if not matches:
            return value

        def replace(match: re.Match[str]) -> str:
            resolved = _lookup_variable(match.group(1), variables)
            if isinstance(resolved, dict | list):
                return json.dumps(resolved, ensure_ascii=False, separators=(",", ":"))
            if resolved is None:
                return ""
            return str(resolved)

        return _PLACEHOLDER.sub(replace, value)
    if isinstance(value, list):
        return [render_template(item, variables) for item in value]
    if isinstance(value, dict):
        return {key: render_template(item, variables) for key, item in value.items()}
    return value


def apply_media_mappings(
    payload: Any,
    mappings: list[GenericMediaMapping],
    sources: dict[str, Any],
) -> Any:
    if not mappings:
        return payload
    if not isinstance(payload, dict):
        raise ProtocolConfigError("配置媒体映射时请求模板顶层必须是 JSON 对象")
    result = copy.deepcopy(payload)
    for mapping in mappings:
        items = _source_items(sources.get(mapping.source))
        if mapping.max_items is not None:
            items = items[: mapping.max_items]
        if not items:
            continue
        rendered_items = [
            render_template(
                mapping.item_template,
                {
                    **item,
                    "item": item,
                    "index": index,
                    "role": item.get("role") or mapping.source,
                    "url": item.get("url") or item.get("image_url"),
                },
            )
            for index, item in enumerate(items)
        ]
        if mapping.operation == "set":
            _set_path(
                result,
                mapping.target_path,
                render_template(
                    mapping.value_template,
                    {
                        **items[0],
                        "item": items[0],
                        "index": 0,
                        "role": items[0].get("role") or mapping.source,
                        "url": items[0].get("url") or items[0].get("image_url"),
                    },
                ),
            )
        elif mapping.operation == "append":
            _append_path(result, mapping.target_path, rendered_items[0], extend=False)
        elif mapping.operation == "append_each":
            _append_path(result, mapping.target_path, rendered_items, extend=True)
        elif mapping.operation == "set_array":
            _set_path(result, mapping.target_path, rendered_items)
        elif mapping.operation == "merge":
            value = rendered_items[0]
            if not isinstance(value, dict):
                raise ProtocolConfigError("媒体 merge 的 item_template 必须渲染为对象")
            _merge_path(result, mapping.target_path, value)
    return result


def extract_json_path(payload: Any, path: str | None, *, required: bool = False) -> Any:
    if path is None or path == "":
        return payload
    current = payload
    for part in path.split("."):
        if isinstance(current, dict):
            if part not in current:
                if required:
                    raise ProtocolConfigError(f"响应缺少字段 {path}")
                return None
            current = current[part]
            continue
        if isinstance(current, list):
            try:
                index = int(part)
            except ValueError as exc:
                if required:
                    raise ProtocolConfigError(f"响应路径 {path} 需要数组索引") from exc
                return None
            if index < 0 or index >= len(current):
                if required:
                    raise ProtocolConfigError(f"响应数组下标越界: {path}")
                return None
            current = current[index]
            continue
        if required:
            raise ProtocolConfigError(f"响应路径 {path} 无法继续解析")
        return None
    return current


def _source_items(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def _path_parts(path: str) -> list[str]:
    parts = [part for part in path.split(".") if part]
    if not parts:
        raise ProtocolConfigError("媒体目标路径不能为空")
    return parts


def _parent_for_path(payload: dict[str, Any], path: str) -> tuple[dict[str, Any], str]:
    parts = _path_parts(path)
    current = payload
    for part in parts[:-1]:
        value = current.get(part)
        if value is None:
            value = {}
            current[part] = value
        if not isinstance(value, dict):
            raise ProtocolConfigError(f"媒体目标路径 {path} 的父级必须是对象")
        current = value
    return current, parts[-1]


def _set_path(payload: dict[str, Any], path: str, value: Any) -> None:
    parent, key = _parent_for_path(payload, path)
    parent[key] = value


def _append_path(
    payload: dict[str, Any],
    path: str,
    value: Any,
    *,
    extend: bool,
) -> None:
    parent, key = _parent_for_path(payload, path)
    current = parent.get(key)
    if current is None:
        current = []
        parent[key] = current
    if not isinstance(current, list):
        raise ProtocolConfigError(f"媒体目标路径 {path} 必须是数组")
    if extend:
        current.extend(value)
    else:
        current.append(value)


def _merge_path(payload: dict[str, Any], path: str, value: dict[str, Any]) -> None:
    parent, key = _parent_for_path(payload, path)
    current = parent.get(key)
    if current is None:
        current = {}
        parent[key] = current
    if not isinstance(current, dict):
        raise ProtocolConfigError(f"媒体目标路径 {path} 必须是对象")
    current.update(value)


def build_auth_headers(
    auth: GenericAuthConfig | None,
    api_key: str,
    variables: dict[str, Any],
    base_headers: dict[str, str] | None = None,
) -> dict[str, str]:
    headers = {
        str(key): str(render_template(value, {**variables, "api_key": api_key}))
        for key, value in (base_headers or {}).items()
    }
    if auth is None or auth.type == "NONE" or auth.type == "QUERY":
        return headers
    if auth.type == "BEARER":
        headers[auth.header_name] = f"{auth.prefix}{api_key}"
        return headers
    headers[auth.header_name] = f"{auth.prefix}{api_key}"
    return headers


def add_query_auth(
    url: str,
    auth: GenericAuthConfig | None,
    api_key: str,
) -> str:
    if auth is None or auth.type != "QUERY":
        return url
    parsed = urlsplit(url)
    query = parse_qsl(parsed.query, keep_blank_values=True)
    query = [(key, value) for key, value in query if key != auth.query_param]
    query.append((auth.query_param, api_key))
    return urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment)
    )


def provider_error_message(
    payload: Any,
    mapping: GenericResponseMapping,
    fallback: str,
    *,
    path_override: str | None = None,
) -> str:
    error_path = path_override or mapping.error_message_path
    if error_path:
        try:
            value = extract_json_path(payload, error_path)
        except ProtocolConfigError:
            value = None
        if isinstance(value, str) and value.strip():
            return value.strip()[:500]
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            return error["message"].strip()[:500]
        if isinstance(error, str) and error.strip():
            return error.strip()[:500]
        message = payload.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()[:500]
    return fallback


def protocol_error(error_code: str, message: str) -> AppError:
    return AppError(422, error_code, message)


def _lookup_variable(path: str, variables: dict[str, Any]) -> Any:
    current: Any = variables
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            raise ProtocolConfigError(f"请求模板变量不存在: {path}")
        current = current[part]
    return current


def _default_template_context(model_name: str) -> dict[str, Any]:
    return {
        "model_name": model_name,
        "prompt": "connection test",
        "system_prompt": "connection test",
        "user_prompt": "connection test",
        "messages": [
            {"role": "system", "content": "connection test"},
            {"role": "user", "content": "connection test"},
        ],
        "duration_sec": 1,
        "aspect_ratio": "9:16",
        "reference_media": [],
        "task_id": "test-task-id",
        "task": "connection_test",
        "metadata": {},
        "api_key": "test-api-key",
    }


def _validate_http_url(value: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError("URL 不能为空")
    parsed = urlsplit(normalized)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("URL 仅支持 http/https")
    if not parsed.hostname:
        raise ValueError("URL 缺少主机名")
    if parsed.username or parsed.password:
        raise ValueError("URL 不得包含用户信息")
    if parsed.fragment:
        raise ValueError("URL 不得包含片段")
    return normalized


def _validate_headers(value: dict[str, str]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for key, header_value in value.items():
        header_name = str(key).strip()
        if not header_name or not _HEADER_NAME.fullmatch(header_name):
            raise ValueError("HTTP Header 名称格式无效")
        normalized[header_name] = str(header_value).replace("\r", "").replace("\n", "")
    return normalized


def _validate_auth(auth: GenericAuthConfig) -> None:
    if auth.type in {"BEARER", "HEADER"} and not _HEADER_NAME.fullmatch(auth.header_name):
        raise ProtocolConfigError("鉴权 Header 名称无效")
    if auth.type == "QUERY" and not auth.query_param:
        raise ProtocolConfigError("Query 鉴权字段不能为空")

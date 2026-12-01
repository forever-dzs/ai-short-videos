"""ModelConfig API Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import ModelTestResultStatus, ModelType


class ModelConfigCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=64)
    model_type: ModelType
    model_name: str = Field(min_length=1, max_length=128)
    base_url: str | None = Field(default=None, max_length=2048)
    api_key: str = Field(min_length=1, max_length=8192)
    enabled: bool = True
    is_default: bool = False
    protocol_config: dict[str, Any] | None = None

    @field_validator("provider", "model_name")
    @classmethod
    def strip_required(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("字段不能为空")
        return normalized

    @field_validator("base_url")
    @classmethod
    def normalize_base_url(cls, value: str | None) -> str | None:
        return _normalize_base_url(value)


class ModelConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str | None = Field(default=None, min_length=1, max_length=64)
    model_type: ModelType | None = None
    model_name: str | None = Field(default=None, min_length=1, max_length=128)
    base_url: str | None = Field(default=None, max_length=2048)
    api_key: str | None = Field(default=None, max_length=8192)
    enabled: bool | None = None
    is_default: bool | None = None
    protocol_config: dict[str, Any] | None = None

    @field_validator("provider", "model_name")
    @classmethod
    def strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("字段不能为空")
        return normalized

    @field_validator("base_url")
    @classmethod
    def normalize_base_url(cls, value: str | None) -> str | None:
        return _normalize_base_url(value)

    @field_validator("api_key")
    @classmethod
    def normalize_api_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class ModelConfigDraftTest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_config_id: uuid.UUID | None = None
    provider: str = Field(min_length=1, max_length=64)
    model_type: ModelType
    model_name: str = Field(min_length=1, max_length=128)
    base_url: str = Field(min_length=1, max_length=2048)
    api_key: str | None = Field(default=None, max_length=8192)
    protocol_config: dict[str, Any] | None = None

    @field_validator("provider", "model_name")
    @classmethod
    def strip_required(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("字段不能为空")
        return normalized

    @field_validator("base_url")
    @classmethod
    def normalize_base_url(cls, value: str) -> str:
        normalized = _normalize_base_url(value)
        if normalized is None:
            raise ValueError("Base URL 不能为空")
        return normalized

    @field_validator("api_key")
    @classmethod
    def normalize_api_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class ModelConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: uuid.UUID
    provider: str
    model_type: ModelType
    model_name: str
    base_url: str | None
    protocol_config: dict[str, Any] | None = None
    api_key_masked: str
    enabled: bool
    is_default: bool
    last_test_status: ModelTestResultStatus | None
    last_tested_at: datetime | None
    supported_video_durations: list[float] | None = None
    max_video_duration_sec: float | None = None
    created_at: datetime
    updated_at: datetime


class ModelTestResultOut(BaseModel):
    status: ModelTestResultStatus
    latency_ms: int | None
    provider: str
    model_name: str
    error_code: str | None
    message: str | None
    tested_at: datetime


def _normalize_base_url(value: str | None) -> str | None:
    normalized = value.strip().rstrip("/") if value else ""
    if not normalized:
        return None
    parsed = urlsplit(normalized)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Base URL 仅支持 http/https")
    if not parsed.hostname:
        raise ValueError("Base URL 缺少主机名")
    if parsed.username or parsed.password:
        raise ValueError("Base URL 不得包含用户信息")
    if parsed.query or parsed.fragment:
        raise ValueError("Base URL 不得包含查询参数或片段")
    return normalized

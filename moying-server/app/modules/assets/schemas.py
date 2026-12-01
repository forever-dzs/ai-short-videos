"""Asset API Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.constants import AssetStatus, AssetType


class AssetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: uuid.UUID
    source_script_id: uuid.UUID | None = None
    asset_type: AssetType
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=10000)
    prompt: str | None = Field(default=None, max_length=10000)
    metadata: dict = Field(default_factory=dict)


class AssetImageUploadCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: uuid.UUID
    source_script_id: uuid.UUID | None = None
    asset_type: AssetType
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1, max_length=10000)
    metadata: dict = Field(default_factory=dict)
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=128)
    size_bytes: int = Field(gt=0)

    @field_validator("name", "description")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("资产名称和资产说明不能为空")
        return stripped


class CompleteAssetImageUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    media_object_id: uuid.UUID
    size_bytes: int | None = Field(default=None, gt=0)
    content_type: str | None = Field(default=None, max_length=128)
    checksum: str | None = Field(default=None, pattern="^[a-fA-F0-9]{64}$")


class AssetImageUploadTicket(BaseModel):
    asset_id: uuid.UUID
    asset_version_id: uuid.UUID
    media_object_id: uuid.UUID
    upload_url: str
    upload_method: str
    upload_headers: dict[str, str]
    expires_at: datetime


class AssetUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=10000)


class AssetOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    project_id: uuid.UUID
    source_script_id: uuid.UUID | None
    script_title: str | None
    asset_type: AssetType
    name: str
    description: str | None
    status: AssetStatus
    current_version: int
    current_version_id: uuid.UUID | None
    thumbnail_url: str | None
    reference_count: int
    created_at: datetime
    updated_at: datetime


class AssetVersionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    asset_id: uuid.UUID
    version: int
    prompt: str | None
    media_object_id: uuid.UUID | None
    metadata: dict
    generation_job_id: uuid.UUID | None
    thumbnail_url: str | None
    width: int | None
    height: int | None
    created_at: datetime


class AssetReferenceOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shot_id: uuid.UUID
    episode_id: uuid.UUID
    episode_no: int
    shot_no: int
    asset_version_id: uuid.UUID


class AssetImageDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def reject_duplicate_assets(self) -> AssetImageDeleteRequest:
        if len(set(self.asset_ids)) != len(self.asset_ids):
            raise ValueError("同一资产不能重复删除图片")
        return self


class AssetImageDeleteItemOut(BaseModel):
    asset_id: uuid.UUID
    status: Literal["DELETED", "REJECTED"]
    message: str


class AssetImageDeleteSummary(BaseModel):
    total_count: int
    deleted_count: int
    rejected_count: int
    media_deleted: int


class AssetImageDeleteBatchOut(BaseModel):
    items: list[AssetImageDeleteItemOut]
    summary: AssetImageDeleteSummary

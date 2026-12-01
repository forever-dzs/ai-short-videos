"""批量删除 API Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.v1.common import DeleteResult, RestoreResult

ResourceDeleteType = Literal[
    "PROJECT",
    "SCRIPT",
    "EPISODE",
    "SHOT",
    "ASSET",
    "VIDEO_GENERATION_BATCH",
    "VIDEO_SEGMENT",
    "EPISODE_VIDEO",
]
RecycleBinStatus = Literal["RECOVERABLE", "EXPIRING", "EXPIRED"]


class BatchDeleteItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_type: ResourceDeleteType
    resource_id: uuid.UUID
    confirm_preserve_references: bool = False


class BatchDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[BatchDeleteItemRequest] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def reject_duplicate_resources(self) -> BatchDeleteRequest:
        keys = {(item.resource_type, item.resource_id) for item in self.items}
        if len(keys) != len(self.items):
            raise ValueError("同一资源不能重复删除")
        return self


class BatchDeleteSummary(BaseModel):
    total_count: int
    deleted_count: int
    rejected_count: int
    pending_count: int


class BatchDeleteResult(BaseModel):
    items: list[DeleteResult]
    summary: BatchDeleteSummary


class BatchRestoreItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_type: ResourceDeleteType
    resource_id: uuid.UUID


class BatchRestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[BatchRestoreItemRequest] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def reject_duplicate_resources(self) -> BatchRestoreRequest:
        keys = {(item.resource_type, item.resource_id) for item in self.items}
        if len(keys) != len(self.items):
            raise ValueError("同一资源不能重复恢复")
        return self


class BatchRestoreSummary(BaseModel):
    total_count: int
    restored_count: int
    rejected_count: int
    pending_count: int


class BatchRestoreResult(BaseModel):
    items: list[RestoreResult]
    summary: BatchRestoreSummary


class RecycleBinResourceOut(BaseModel):
    resource_type: str
    resource_id: uuid.UUID
    cascade: bool


class RecycleBinItemOut(BaseModel):
    batch_id: uuid.UUID
    root_resource_type: ResourceDeleteType
    root_resource_id: uuid.UUID
    root_name: str
    project_id: uuid.UUID | None
    project_name: str | None
    thumbnail_url: str | None
    deleted_at: datetime
    purge_after: datetime | None
    remaining_seconds: int | None
    item_counts: dict[str, int]
    deleted_by: uuid.UUID | None
    restorable: bool
    blocked_reason: str | None
    status: RecycleBinStatus


class RecycleBinDetailOut(RecycleBinItemOut):
    items: list[RecycleBinResourceOut]


class PermanentDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def reject_duplicate_batches(self) -> PermanentDeleteRequest:
        if len(set(self.batch_ids)) != len(self.batch_ids):
            raise ValueError("同一回收站记录不能重复删除")
        return self


class PermanentDeleteItemResult(BaseModel):
    batch_id: uuid.UUID
    root_resource_type: str | None = None
    root_resource_id: uuid.UUID | None = None
    status: Literal["DELETED", "REJECTED"]
    message: str
    error_code: str | None = None
    media_deleted: int = 0


class PermanentDeleteSummary(BaseModel):
    total_count: int
    deleted_count: int
    rejected_count: int


class PermanentDeleteBatchResult(BaseModel):
    items: list[PermanentDeleteItemResult]
    summary: PermanentDeleteSummary

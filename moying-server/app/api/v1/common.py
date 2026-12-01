"""API 层通用 DTO。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.core.constants import DeleteStatus, RestoreStatus


class DeleteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_type: str
    resource_id: uuid.UUID
    status: DeleteStatus
    parent_resource_id: uuid.UUID | None = None
    cascade: bool = False
    pending_reason: str | None = None
    error_code: str | None = None
    message: str
    deletion_batch_id: uuid.UUID | None = None


class RestoreResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_type: str
    resource_id: uuid.UUID
    status: RestoreStatus
    restored_at: datetime | None = None
    error_code: str | None = None
    message: str

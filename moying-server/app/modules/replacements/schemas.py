"""Replacement history API schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

ReplacementKind = Literal["RESET_STORYBOARD", "RESET_EPISODES"]


class ReplacementHistoryItemOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: uuid.UUID
    kind: ReplacementKind
    root_name: str
    project_id: uuid.UUID
    script_id: uuid.UUID | None
    episode_id: uuid.UUID | None
    parent_batch_id: uuid.UUID | None
    created_at: datetime
    purge_after: datetime | None
    remaining_seconds: int | None
    item_counts: dict[str, int]
    source_job_id: uuid.UUID | None
    dependent_count: int
    restorable: bool
    blocked_reason: str | None


class ReplacementRestoreResult(BaseModel):
    restored_batch_id: uuid.UUID
    archived_current_batch_id: uuid.UUID | None
    message: str


class ReplacementDeleteResult(BaseModel):
    batch_id: uuid.UUID
    deleted_batch_count: int
    message: str

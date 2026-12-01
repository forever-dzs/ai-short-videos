"""Episode API Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import DurationStrategy


class SaveEpisodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=1)
    content_markdown: str = Field(min_length=1)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    target_duration_sec: int | None = Field(default=None, ge=1, le=3600)


class SplitShotsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_version: int = Field(ge=1)
    target_duration_sec: int = Field(ge=1, le=3600)
    default_shot_duration_sec: int = Field(default=15, ge=3, le=30)
    duration_strategy: DurationStrategy = DurationStrategy.AI_ADAPTIVE
    model_config_id: uuid.UUID | None = None
    reset_downstream: bool = False


class EpisodeOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    script_id: uuid.UUID
    episode_no: int
    title: str
    target_duration_sec: int
    current_version: int
    status: str
    shot_total: int
    video_shot_total: int
    video_shot_completed: int
    video_segment_total: int
    video_segment_completed: int
    episode_video_total: int
    progress: float | None
    created_at: datetime
    updated_at: datetime


class EpisodeDetailOut(EpisodeOut):
    source_script_version_id: uuid.UUID | None
    content_markdown: str
    content_json: dict
    content_hash: str


class EpisodeVersionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    episode_id: uuid.UUID
    version: int
    content_markdown: str
    content_json: dict
    content_hash: str
    target_duration_sec: int
    source_script_version_id: uuid.UUID | None
    created_at: datetime

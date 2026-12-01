"""Storyboard API Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import ReviewStatus, ShotStatus


class ShotAssetRefOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    asset_id: uuid.UUID
    asset_version_id: uuid.UUID
    asset_name: str
    asset_type: str
    asset_prompt: str | None = None
    asset_description: str | None = None
    relation_type: str
    relation_source: Literal["SHOT", "REFERENCE"] = "SHOT"
    thumbnail_url: str | None = None
    prompt_reference_enabled: bool = True
    reference_status: Literal[
        "ACTIVE",
        "ASSET_DELETED",
        "NO_IMAGE",
        "MEDIA_UNAVAILABLE",
    ] = "ACTIVE"


class ShotOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    project_id: uuid.UUID
    episode_id: uuid.UUID
    shot_no: int
    title: str | None
    status: ShotStatus
    current_version: int
    current_version_id: uuid.UUID | None
    scene_description: str
    dialogue: str | None
    camera_movement: str | None
    image_prompt: str | None
    video_prompt: str | None
    duration_sec: float
    shot_size: str | None
    review_status: ReviewStatus
    has_video: bool
    video_count: int
    assets: list[ShotAssetRefOut]
    created_at: datetime
    updated_at: datetime


class ShotVersionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    shot_id: uuid.UUID
    version: int
    scene_description: str
    dialogue: str | None
    camera_movement: str | None
    image_prompt: str | None
    video_prompt: str | None
    video_prompt_override: str | None
    duration_sec: float
    shot_size: str | None
    review_status: ReviewStatus
    source_episode_version_id: uuid.UUID | None
    content_hash: str
    created_at: datetime


class ShotDetailOut(BaseModel):
    shot: ShotOut
    version: ShotVersionOut
    video_prompt_preview: str
    review_history: list[ShotVersionOut]


class UpdateShotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=1)
    scene_description: str = Field(min_length=1, max_length=10000)
    dialogue: str | None = Field(default=None, max_length=10000)
    camera_movement: str | None = Field(default=None, max_length=1000)
    image_prompt: str | None = Field(default=None, max_length=10000)
    video_prompt: str | None = Field(default=None, max_length=10000)
    duration_sec: float = Field(gt=0, le=60)
    shot_size: str | None = Field(default=None, max_length=32)


class UpdateShotPromptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=1)
    image_prompt: str | None = Field(default=None, max_length=10000)
    video_prompt: str | None = Field(default=None, max_length=10000)
    use_default: bool = False
    reference_asset_version_ids: list[uuid.UUID] | None = Field(
        default=None,
        max_length=50,
    )


class BindShotAssetsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=1)
    asset_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)

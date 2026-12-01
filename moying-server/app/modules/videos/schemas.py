"""Video API Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.constants import AIGCLabelStatus, EpisodeVideoStatus, VideoSegmentStatus


class GenerateEpisodeVideoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_version_id: uuid.UUID
    model_config_id: uuid.UUID
    shot_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=200)
    allow_split: bool = False
    aspect_ratio: str = Field(min_length=3, max_length=16)
    generation_strategy: str | None = Field(default=None, max_length=64)
    prompt_override: str | None = Field(default=None, max_length=10000)
    force_new_batch: bool = False
    first_frame_asset_version_id: uuid.UUID | None = None
    last_frame_asset_version_id: uuid.UUID | None = None
    reference_image_asset_version_ids: list[uuid.UUID] | None = Field(
        default=None,
        max_length=9,
    )

    @model_validator(mode="after")
    def validate_media_roles(self) -> GenerateEpisodeVideoRequest:
        if (
            self.first_frame_asset_version_id is not None
            and self.first_frame_asset_version_id == self.last_frame_asset_version_id
        ):
            raise ValueError("首帧和尾帧不能使用同一个资产版本")
        has_roles = bool(
            self.first_frame_asset_version_id
            or self.last_frame_asset_version_id
            or self.reference_image_asset_version_ids is not None
        )
        if has_roles and (self.shot_ids is None or len(self.shot_ids) != 1):
            raise ValueError("首尾帧和参考图选择仅支持单镜头生成")
        if self.last_frame_asset_version_id and not self.first_frame_asset_version_id:
            raise ValueError("设置尾帧时必须同时设置首帧")
        return self


class ComposeEpisodeVideoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    audio_media_object_id: uuid.UUID | None = None
    resolution: str = Field(default="1080x1920", max_length=32)
    frame_rate: int = Field(default=30, ge=1, le=120)
    audio_strategy: str | None = Field(default=None, max_length=32)
    subtitle_enabled: bool = False
    subtitle_media_object_id: uuid.UUID | None = None


class VideoSegmentOut(BaseModel):
    id: uuid.UUID
    generation_batch_id: uuid.UUID
    project_id: uuid.UUID
    episode_id: uuid.UUID
    shot_id: uuid.UUID
    shot_version_id: uuid.UUID
    segment_no: int
    name: str
    provider_task_id: uuid.UUID | None
    media_object_id: uuid.UUID | None
    status: VideoSegmentStatus
    duration_sec: float | None
    aspect_ratio: str
    label_status: AIGCLabelStatus
    preview_url: str | None
    thumbnail_url: str | None
    created_at: datetime
    updated_at: datetime


class VideoGenerationBatchOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    project_id: uuid.UUID
    episode_id: uuid.UUID
    source_episode_version_id: uuid.UUID
    job_id: uuid.UUID | None
    retry_of_batch_id: uuid.UUID | None
    status: EpisodeVideoStatus
    aspect_ratio: str | None
    segment_total: int
    segment_completed: int
    input_snapshot: dict
    created_at: datetime
    updated_at: datetime


class EpisodeVideoOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    episode_id: uuid.UUID
    generation_batch_id: uuid.UUID
    name: str
    media_object_id: uuid.UUID | None
    status: str
    duration_sec: float | None
    width: int | None
    height: int | None
    aspect_ratio: str
    thumbnail_url: str | None
    codec: str | None
    label_status: AIGCLabelStatus
    downloadable: bool
    preview_url: str | None
    created_at: datetime
    updated_at: datetime


class SegmentVideoLibraryItem(BaseModel):
    resource_type: Literal["SEGMENT"] = "SEGMENT"
    data: VideoSegmentOut


class EpisodeVideoLibraryItem(BaseModel):
    resource_type: Literal["EPISODE_VIDEO"] = "EPISODE_VIDEO"
    data: EpisodeVideoOut


VideoLibraryItemOut = Annotated[
    SegmentVideoLibraryItem | EpisodeVideoLibraryItem,
    Field(discriminator="resource_type"),
]


class DownloadTicketOut(BaseModel):
    download_url: str
    expires_at: datetime
    filename: str
    mime_type: str
    size_bytes: int | None

"""User generation preference schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import DurationStrategy


class UserPreferenceOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_aspect_ratio: str
    default_episode_count: int
    default_episode_duration_sec: int
    default_shot_duration_sec: int
    default_duration_strategy: DurationStrategy
    script_revision_limit: int
    episode_split_revision_limit: int
    storyboard_revision_limit: int
    analysis_depth: str
    analysis_max_chunks: int
    transient_retry_limit: int
    retry_backoff_seconds: int
    video_segment_strategy: str
    asset_image_profile: str


class UserPreferenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_aspect_ratio: str | None = Field(
        default=None,
        pattern="^(9:16|16:9|1:1)$",
    )
    default_episode_count: int | None = Field(default=None, ge=1, le=60)
    default_episode_duration_sec: int | None = Field(default=None, ge=1, le=3600)
    default_shot_duration_sec: int | None = Field(default=None, ge=3, le=30)
    default_duration_strategy: DurationStrategy | None = None
    script_revision_limit: int | None = Field(default=None, ge=0, le=5)
    episode_split_revision_limit: int | None = Field(default=None, ge=0, le=5)
    storyboard_revision_limit: int | None = Field(default=None, ge=0, le=5)
    analysis_depth: str | None = Field(
        default=None,
        pattern="^(FAST|STANDARD|DEEP)$",
    )
    analysis_max_chunks: int | None = Field(default=None, ge=1, le=8)
    transient_retry_limit: int | None = Field(default=None, ge=0, le=3)
    retry_backoff_seconds: int | None = Field(default=None, ge=5, le=120)
    video_segment_strategy: str | None = Field(
        default=None,
        pattern="^(AUTO|PREFER_5S|PREFER_10S)$",
    )
    asset_image_profile: str | None = Field(
        default=None,
        pattern="^(STANDARD|THREE_VIEW|SINGLE_VIEW)$",
    )

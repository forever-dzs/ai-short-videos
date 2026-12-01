"""Project API Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import ProjectStatus


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=10000)


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=10000)
    status: ProjectStatus | None = None


class CostCurrencyTotal(BaseModel):
    currency: str
    amount: Decimal
    estimated_amount: Decimal
    provider_reported_amount: Decimal


class ProjectOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    name: str
    description: str | None
    status: ProjectStatus
    novel_name: str | None
    episode_total: int
    episode_completed: int
    storyboard_episode_completed: int
    shot_total: int
    video_shot_total: int
    video_shot_completed: int
    video_segment_total: int
    video_segment_completed: int
    episode_video_total: int
    asset_total: int
    progress: float | None
    cost_by_currency: list[CostCurrencyTotal]
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None


class ProjectOverview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: uuid.UUID
    episode_total: int
    episode_completed: int
    storyboard_episode_completed: int
    shot_total: int
    video_shot_total: int
    video_shot_completed: int
    video_segment_total: int
    video_segment_completed: int
    episode_video_total: int
    asset_total: int
    progress: float | None
    cost_by_currency: list[CostCurrencyTotal]
    updated_at: datetime

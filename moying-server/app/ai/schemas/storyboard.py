"""Storyboard 规划、生成、资产提取与审核 Schema。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.constants import AssetType, ReviewStatus


class StoryboardBeat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    beat_no: int = Field(ge=1)
    summary: str = Field(min_length=1, max_length=4000)
    target_duration_sec: float = Field(gt=0, le=60)


class StoryboardPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    beats: list[StoryboardBeat] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_beats(self) -> StoryboardPlan:
        numbers = [beat.beat_no for beat in self.beats]
        if numbers != list(range(1, len(numbers) + 1)):
            raise ValueError("beat_no 必须从 1 连续递增")
        return self


class PlannedShot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shot_no: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=255)
    scene_description: str = Field(min_length=1, max_length=10000)
    dialogue: str | None = Field(default=None, max_length=10000)
    camera_movement: str | None = Field(default=None, max_length=1000)
    image_prompt: str | None = Field(default=None, max_length=10000)
    video_prompt: str | None = Field(default=None, max_length=10000)
    duration_sec: float = Field(gt=0, le=60)
    shot_size: str | None = Field(default=None, max_length=32)
    review_status: ReviewStatus = ReviewStatus.PENDING


class StoryboardOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shots: list[PlannedShot] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_shots(self) -> StoryboardOutput:
        numbers = [shot.shot_no for shot in self.shots]
        if numbers != list(range(1, len(numbers) + 1)):
            raise ValueError("shot_no 必须从 1 连续递增")
        return self


class ExtractedAsset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_type: AssetType
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1, max_length=4000)
    prompt: str = Field(min_length=1, max_length=10000)
    relation_type: str = Field(min_length=1, max_length=24)
    shot_nos: list[int] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_shot_nos(self) -> ExtractedAsset:
        if any(shot_no < 1 for shot_no in self.shot_nos):
            raise ValueError("shot_nos 必须为正整数")
        if self.shot_nos != sorted(set(self.shot_nos)):
            raise ValueError("shot_nos 必须去重并按升序排列")
        return self


class AssetExtractionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assets: list[ExtractedAsset] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def validate_unique_assets(self) -> AssetExtractionOutput:
        keys = [(asset.asset_type, asset.name) for asset in self.assets]
        if len(keys) != len(set(keys)):
            raise ValueError("同名同类型资产只能输出一次")
        return self


class StoryboardIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=2000)
    severity: str = Field(pattern="^(LOW|MEDIUM|HIGH)$")


class StoryboardReviewOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ReviewStatus
    score: int = Field(ge=0, le=100)
    issues: list[StoryboardIssue] = Field(default_factory=list, max_length=100)
    feedback: str = Field(min_length=1, max_length=5000)

    @model_validator(mode="after")
    def reject_pending(self) -> StoryboardReviewOutput:
        if self.status is ReviewStatus.PENDING:
            raise ValueError("Reviewer 不得返回 PENDING")
        return self


class ContentModerationOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ReviewStatus
    reason: str = Field(min_length=1, max_length=5000)
    risk_categories: list[str] = Field(default_factory=list, max_length=50)


class PromptInjectionCheckOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detected: bool
    indicators: list[str] = Field(default_factory=list, max_length=50)
    risk_level: str = Field(pattern="^(LOW|MEDIUM|HIGH)$")

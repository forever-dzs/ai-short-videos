"""剧本生成、审查、拆集和 Markdown 结构化 Schema。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.constants import ReviewStatus


class ScriptGenerationOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=255)
    logline: str = Field(min_length=1, max_length=2000)
    markdown: str = Field(min_length=1)


class ReviewIssue(BaseModel):
    model_config = ConfigDict(extra="ignore")

    category: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=2000)
    severity: str = Field(pattern="^(LOW|MEDIUM|HIGH)$")


class ScriptReviewOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    status: ReviewStatus
    score: int = Field(ge=0, le=100)
    issues: list[ReviewIssue] = Field(default_factory=list, max_length=100)
    feedback: str = Field(min_length=1, max_length=5000)

    @model_validator(mode="after")
    def reject_pending_review(self) -> ScriptReviewOutput:
        if self.status is ReviewStatus.PENDING:
            raise ValueError("Reviewer 不得返回 PENDING")
        return self


class EpisodePlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_no: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=255)
    content_markdown: str = Field(min_length=1)
    target_duration_sec: int = Field(ge=1, le=3600)


class EpisodeSplitOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episodes: list[EpisodePlan] = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def validate_sequence(self) -> EpisodeSplitOutput:
        numbers = [item.episode_no for item in self.episodes]
        if numbers != list(range(1, len(numbers) + 1)):
            raise ValueError("episode_no 必须从 1 连续递增")
        return self


class ScriptSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: int = Field(ge=1, le=6)
    heading: str
    content: str


class ScriptDocument(BaseModel):
    """由后端从 Markdown 确定性生成，前端不得直接提交。"""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=255)
    sections: list[ScriptSection] = Field(default_factory=list, max_length=1000)
    character_names: list[str] = Field(default_factory=list, max_length=500)
    dialogue_lines: list[str] = Field(default_factory=list, max_length=5000)
    word_count: int = Field(ge=0)

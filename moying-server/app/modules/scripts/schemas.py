"""Script API Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class GenerateScriptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    novel_id: uuid.UUID
    model_config_id: uuid.UUID | None = None
    episode_count: int | None = Field(default=None, ge=1, le=60)
    genre: str | None = Field(default=None, max_length=100)


class SaveScriptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=1)
    content_markdown: str = Field(min_length=1)


class SplitEpisodesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_script_version: int = Field(ge=1)
    model_config_id: uuid.UUID | None = None
    reset_downstream: bool = False


class ScriptOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    project_id: uuid.UUID
    source_novel_id: uuid.UUID | None
    title: str
    version: int
    episode_count: int
    content_markdown: str
    content_json: dict
    content_hash: str
    status: str
    prompt_key: str | None
    prompt_version: str | None
    created_at: datetime
    updated_at: datetime


class ScriptVersionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    script_id: uuid.UUID
    version: int
    content_markdown: str
    content_json: dict
    content_hash: str
    source_novel_id: uuid.UUID | None
    source_novel_hash: str | None
    prompt_key: str | None
    prompt_version: str | None
    created_at: datetime

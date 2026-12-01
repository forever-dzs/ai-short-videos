"""Novel API Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import NovelParseStatus


class NovelUploadCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=128)
    size_bytes: int = Field(gt=0)
    sha256: str | None = Field(default=None, pattern="^[a-fA-F0-9]{64}$")

    @field_validator("filename")
    @classmethod
    def strip_filename(cls, value: str) -> str:
        return value.strip()


class CompleteNovelUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    size_bytes: int | None = Field(default=None, gt=0)
    content_type: str | None = Field(default=None, max_length=128)
    checksum: str | None = Field(default=None, pattern="^[a-fA-F0-9]{64}$")


class ParseNovelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_config_id: uuid.UUID | None = None
    episode_count: int | None = Field(default=None, ge=1, le=60)
    genre: str | None = Field(default=None, max_length=100)


class NovelUploadTicket(BaseModel):
    novel_id: uuid.UUID
    media_object_id: uuid.UUID
    upload_url: str
    upload_method: str
    upload_headers: dict[str, str]
    expires_at: datetime


class NovelChapterOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    index: int
    title: str
    word_count: int
    locked: bool = False


class NovelOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    filename: str
    media_object_id: uuid.UUID
    parse_status: NovelParseStatus
    word_count: int
    chapter_count: int
    chapters: list[NovelChapterOut]
    parsed_metadata: dict
    created_at: datetime
    updated_at: datetime

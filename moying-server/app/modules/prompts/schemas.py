"""Prompt management API schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PromptTemplateOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_key: str
    title: str
    description: str
    content: str
    default_content: str
    default_version: str
    custom_version: int | None
    is_customized: bool
    required_placeholders: list[str]
    locked_rules: list[str]
    updated_at: datetime | None


class PromptTemplateUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=60000)

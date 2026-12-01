"""Image generation API Schema。"""

import uuid

from pydantic import BaseModel, ConfigDict, Field


class GenerateAssetImageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_config_id: uuid.UUID | None = None
    prompt: str | None = Field(default=None, max_length=10000)
    force_new_version: bool = True

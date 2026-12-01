"""SSE 事件 Schema。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SSEEventRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: int
    event: str
    data: dict
    created_at: datetime


class EventCompensationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SSEEventRecord]
    next_after_id: int
    has_more: bool

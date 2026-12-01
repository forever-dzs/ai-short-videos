"""Cost API Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class CostRecordOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    job_id: uuid.UUID | None
    project_id: uuid.UUID | None
    provider_task_id: uuid.UUID | None
    provider: str
    model_name: str
    model_type: str
    usage_type: str
    input_tokens: int | None
    output_tokens: int | None
    image_count: int | None
    video_seconds: float | None
    amount: Decimal
    currency: str
    source: str
    price_version: str | None
    created_at: datetime


class CostCurrencyTotal(BaseModel):
    currency: str
    amount: Decimal
    estimated_amount: Decimal
    provider_reported_amount: Decimal


class CostSummaryOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    range: str
    from_: datetime = Field(alias="from")
    to: datetime
    record_count: int
    by_currency: list[CostCurrencyTotal]
    updated_at: datetime

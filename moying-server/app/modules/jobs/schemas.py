"""Job API Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.constants import JobStatus


class JobOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    user_id: uuid.UUID
    project_id: uuid.UUID | None
    parent_job_id: uuid.UUID | None
    job_type: str
    status: JobStatus
    stage: str | None
    progress: float | None
    waiting_reason: str | None
    attempt_no: int
    max_attempts: int
    retryable: bool = False
    has_retry_child: bool = False
    retry_child_job_id: uuid.UUID | None = None
    retry_resolved_by_job_id: uuid.UUID | None = None
    retry_resolved_at: datetime | None = None
    input_summary: dict
    output_payload: dict | None
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime


class JobAttemptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: uuid.UUID
    job_id: uuid.UUID
    attempt_no: int
    worker_id: str | None
    status: str
    stage: str | None
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class JobAccepted(BaseModel):
    job_id: uuid.UUID
    status: JobStatus
    accepted_at: datetime


class BatchJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def reject_duplicates(self) -> BatchJobRequest:
        if len(self.job_ids) != len(set(self.job_ids)):
            raise ValueError("job_ids 不能重复")
        return self


class BatchJobItem(BaseModel):
    job_id: uuid.UUID
    success: bool
    job: JobOut | None = None
    error_code: str | None = None
    message: str


class BatchJobResult(BaseModel):
    items: list[BatchJobItem]


class CostCurrencyTotal(BaseModel):
    currency: str
    amount: Decimal
    estimated_amount: Decimal
    provider_reported_amount: Decimal


class TodayCost(BaseModel):
    by_currency: list[CostCurrencyTotal] = Field(description="按币种分组，不跨币种相加")


class JobStatsOut(BaseModel):
    total_count: int = Field(description="当前用户全部任务数")
    running_count: int = Field(description="仅统计 RUNNING 任务")
    queued_count: int = Field(description="仅统计 QUEUED 任务")
    pending_count: int = Field(description="仅统计 PENDING 任务")
    waiting_provider_count: int = Field(description="WAITING_PROVIDER 任务数")
    waiting_review_count: int = Field(description="WAITING_REVIEW 任务数")
    failed_today_count: int = Field(
        description="按 UTC 自然日统计今日待处理失败任务，不含已由重试解决的历史失败"
    )
    today_cost: TodayCost = Field(description="按 UTC 自然日汇总的模型调用成本")

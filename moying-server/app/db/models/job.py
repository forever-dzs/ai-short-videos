"""Job、执行尝试与 ProviderTask。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import JobStatus, ProviderTaskStatus
from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, json_type


class Job(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','QUEUED','RUNNING','WAITING_PROVIDER',"
            "'WAITING_REVIEW','CANCELLING','SUCCEEDED','FAILED','CANCELLED')",
            name="jobs_status",
        ),
        CheckConstraint("progress IS NULL OR progress BETWEEN 0 AND 100", name="jobs_progress"),
        CheckConstraint("attempt_no >= 0 AND max_attempts > 0", name="jobs_attempts"),
        Index(
            "idx_jobs_user_status_created",
            "user_id",
            "status",
            text("created_at DESC"),
        ),
        Index("idx_jobs_status_lease", "status", "lease_expires_at"),
        Index(
            "idx_jobs_dispatch",
            "status",
            text("priority DESC"),
            "created_at",
            postgresql_where=text("status IN ('PENDING','QUEUED')"),
        ),
        Index(
            "uq_jobs_parent_job_id",
            "parent_job_id",
            unique=True,
            postgresql_where=text("parent_job_id IS NOT NULL"),
            sqlite_where=text("parent_job_id IS NOT NULL"),
        ),
        Index("idx_jobs_retry_resolved_by", "retry_resolved_by_job_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=True
    )
    parent_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=True
    )
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=JobStatus.PENDING.value,
        server_default=JobStatus.PENDING.value,
    )
    stage: Mapped[str | None] = mapped_column(String(100), nullable=True)
    progress: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    waiting_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    input_payload: Mapped[dict] = mapped_column(json_type(), nullable=False)
    output_payload: Mapped[dict | None] = mapped_column(json_type(), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_resolved_by_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )
    retry_resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    worker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    queue_name: Mapped[str] = mapped_column(
        String(100), nullable=False, default="moying", server_default="moying"
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3, server_default="3"
    )
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancel_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class JobAttempt(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "job_attempts"
    __table_args__ = (
        UniqueConstraint("job_id", "attempt_no", name="uq_job_attempt_no"),
        CheckConstraint("attempt_no > 0", name="job_attempt_no"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False
    )
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    worker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    stage: Mapped[str | None] = mapped_column(String(100), nullable=True)
    input_snapshot: Mapped[dict] = mapped_column(json_type(), nullable=False)
    output_snapshot: Mapped[dict | None] = mapped_column(json_type(), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )


class ProviderTask(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "provider_tasks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('CREATED','SUBMITTED','RUNNING','SUCCEEDED','FAILED',"
            "'CANCEL_REQUESTED','CANCELLED','UNKNOWN')",
            name="provider_tasks_status",
        ),
        CheckConstraint("attempt_no > 0", name="provider_tasks_attempt"),
        Index(
            "uq_provider_tasks_external_id",
            "provider",
            "provider_task_id",
            unique=True,
            postgresql_where=text("provider_task_id IS NOT NULL"),
            sqlite_where=text("provider_task_id IS NOT NULL"),
        ),
        Index(
            "idx_provider_tasks_poll",
            "status",
            "next_poll_at",
            postgresql_where=text("status IN ('SUBMITTED','RUNNING','UNKNOWN')"),
        ),
        Index("idx_provider_tasks_job", "job_id", "created_at"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    provider_task_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ProviderTaskStatus.CREATED.value,
        server_default=ProviderTaskStatus.CREATED.value,
    )
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    request_payload: Mapped[dict] = mapped_column(json_type(), nullable=False)
    response_payload: Mapped[dict | None] = mapped_column(json_type(), nullable=True)
    result_payload: Mapped[dict | None] = mapped_column(json_type(), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_poll_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

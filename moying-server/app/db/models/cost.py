"""模型调用成本明细。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BIGINT,
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin


class CostRecord(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "cost_records"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="cost_records_amount"),
        CheckConstraint(
            "source IN ('ESTIMATED','PROVIDER_REPORTED')",
            name="cost_records_source",
        ),
        Index(
            "idx_cost_records_user_project_time",
            "user_id",
            "project_id",
            text("recorded_at DESC"),
        ),
        Index("idx_cost_records_job", "job_id", text("recorded_at DESC")),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=True
    )
    provider_task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("provider_tasks.id", ondelete="RESTRICT"),
        nullable=True,
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    model_type: Mapped[str] = mapped_column(String(16), nullable=False)
    usage_type: Mapped[str] = mapped_column(String(32), nullable=False)
    input_tokens: Mapped[int | None] = mapped_column(BIGINT, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(BIGINT, nullable=True)
    image_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    video_seconds: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    source: Mapped[str] = mapped_column(String(24), nullable=False)
    price_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )

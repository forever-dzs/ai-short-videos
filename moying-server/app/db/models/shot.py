"""分镜与版本模型。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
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

from app.core.constants import ReviewStatus, ShotStatus
from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Shot(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "shots"
    __table_args__ = (
        CheckConstraint("shot_no > 0", name="shots_no"),
        CheckConstraint(
            "status IN ('DRAFT','READY','GENERATING','COMPLETED','FAILED')",
            name="shots_status",
        ),
        Index(
            "uq_shots_episode_no_active",
            "episode_id",
            "shot_no",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
        Index(
            "idx_shots_project_episode",
            "project_id",
            "episode_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    episode_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("episodes.id", ondelete="RESTRICT"), nullable=False
    )
    shot_no: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=ShotStatus.DRAFT.value,
        server_default=ShotStatus.DRAFT.value,
    )
    current_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    deletion_batch_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    purge_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ShotVersion(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "shot_versions"
    __table_args__ = (
        UniqueConstraint("shot_id", "version_no", name="uq_shot_versions_no"),
        CheckConstraint("duration_sec > 0", name="shot_versions_duration"),
        CheckConstraint(
            "review_status IN ('PENDING','APPROVED','NEEDS_REVISION','REJECTED')",
            name="shot_versions_review_status",
        ),
    )

    shot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("shots.id", ondelete="RESTRICT"), nullable=False
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    scene_description: Mapped[str] = mapped_column(Text, nullable=False)
    dialogue: Mapped[str | None] = mapped_column(Text, nullable=True)
    camera_movement: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    video_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    video_prompt_override: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_sec: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    shot_size: Mapped[str | None] = mapped_column(String(32), nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=ReviewStatus.PENDING.value,
        server_default=ReviewStatus.PENDING.value,
    )
    source_episode_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("episode_versions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    content_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )

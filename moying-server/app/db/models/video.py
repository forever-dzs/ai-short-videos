"""视频批次、片段与整集视频。"""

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
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import EpisodeVideoStatus, VideoSegmentStatus
from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, json_type


class VideoGenerationBatch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "video_generation_batches"
    __table_args__ = (
        Index(
            "idx_video_batches_episode_created",
            "episode_id",
            text("created_at DESC"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    episode_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("episodes.id", ondelete="RESTRICT"), nullable=False
    )
    source_episode_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("episode_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=True
    )
    retry_of_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("video_generation_batches.id", ondelete="RESTRICT"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="PLANNING", server_default="PLANNING"
    )
    input_snapshot: Mapped[dict] = mapped_column(json_type(), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deletion_batch_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    purge_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VideoSegment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "video_segments"
    __table_args__ = (
        UniqueConstraint("generation_batch_id", "segment_no", name="uq_video_segments_batch_no"),
        CheckConstraint("segment_no > 0", name="video_segments_no"),
        CheckConstraint(
            "status IN ('PENDING','PLANNED','SUBMITTING','WAITING_PROVIDER',"
            "'SUCCEEDED','FAILED','CANCELLED')",
            name="video_segments_status",
        ),
        CheckConstraint(
            "reused_from_segment_id IS NULL OR reused_from_segment_id <> id",
            name="video_segments_reuse_not_self",
        ),
        Index(
            "idx_video_segments_episode_status",
            "episode_id",
            "status",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "idx_video_segments_batch_status",
            "generation_batch_id",
            "status",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    generation_batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("video_generation_batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    episode_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("episodes.id", ondelete="RESTRICT"), nullable=False
    )
    shot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("shots.id", ondelete="RESTRICT"), nullable=False
    )
    shot_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("shot_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    segment_no: Mapped[int] = mapped_column(Integer, nullable=False)
    provider_task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("provider_tasks.id", ondelete="RESTRICT"),
        nullable=True,
    )
    media_object_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("media_objects.id", ondelete="RESTRICT"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=VideoSegmentStatus.PENDING.value,
        server_default=VideoSegmentStatus.PENDING.value,
    )
    duration_sec: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    aspect_ratio: Mapped[str] = mapped_column(String(16), nullable=False)
    input_snapshot: Mapped[dict] = mapped_column(json_type(), nullable=False)
    reused_from_segment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("video_segments.id", ondelete="RESTRICT"),
        nullable=True,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deletion_batch_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    purge_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EpisodeVideo(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "episode_videos"
    __table_args__ = (
        CheckConstraint(
            "status IN ('COMPOSING','PROCESSING_LABEL','READY','FAILED')",
            name="episode_videos_status",
        ),
        Index(
            "idx_episode_videos_episode_created",
            "episode_id",
            text("created_at DESC"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    episode_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("episodes.id", ondelete="RESTRICT"), nullable=False
    )
    generation_batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("video_generation_batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    media_object_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("media_objects.id", ondelete="RESTRICT"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=EpisodeVideoStatus.COMPOSING.value,
        server_default=EpisodeVideoStatus.COMPOSING.value,
    )
    duration_sec: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    codec: Mapped[str | None] = mapped_column(String(64), nullable=True)
    downloadable_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    deletion_batch_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    purge_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

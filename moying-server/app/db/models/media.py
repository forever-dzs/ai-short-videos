"""媒体对象；AIGC 标识状态的唯一权威来源。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BIGINT,
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import AIGCLabelStatus, MediaObjectStatus
from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, json_type


class MediaObject(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "media_objects"
    __table_args__ = (
        UniqueConstraint("storage_key", name="uq_media_objects_storage_key"),
        CheckConstraint("size_bytes >= 0", name="media_objects_size"),
        CheckConstraint(
            "status IN ('UPLOADING','READY','FAILED','DELETE_PENDING','DELETED')",
            name="media_objects_status",
        ),
        CheckConstraint(
            "label_status IN ('PENDING','PROCESSING','APPLIED','FAILED')",
            name="media_objects_label_status",
        ),
        CheckConstraint(
            "label_status <> 'APPLIED' OR "
            "(label_applied_at IS NOT NULL AND label_policy_version IS NOT NULL)",
            name="media_objects_label_applied",
        ),
        CheckConstraint(
            "derived_from_media_object_id IS NULL OR derived_from_media_object_id <> id",
            name="media_objects_derived_not_self",
        ),
        Index(
            "idx_media_objects_retention",
            "retention_until",
            postgresql_where=text("status='READY'"),
        ),
        Index("idx_media_objects_owner", "user_id", "project_id"),
        Index(
            "idx_media_objects_derived_from",
            "derived_from_media_object_id",
            postgresql_where=text("derived_from_media_object_id IS NOT NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=True,
    )
    storage_provider: Mapped[str] = mapped_column(
        String(32), nullable=False, default="MINIO", server_default="MINIO"
    )
    bucket: Mapped[str] = mapped_column(String(128), nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BIGINT, nullable=False)
    sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    media_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=MediaObjectStatus.UPLOADING.value,
        server_default=MediaObjectStatus.UPLOADING.value,
    )
    aigc_label_required: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default=text("false")
    )
    label_payload: Mapped[dict | None] = mapped_column(json_type(), nullable=True)
    label_policy_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    label_applied_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    label_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=AIGCLabelStatus.PENDING.value,
        server_default=AIGCLabelStatus.PENDING.value,
    )
    content_identifier: Mapped[str | None] = mapped_column(String(255), nullable=True)
    derived_from_media_object_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("media_objects.id", ondelete="RESTRICT"),
        nullable=True,
    )
    retention_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

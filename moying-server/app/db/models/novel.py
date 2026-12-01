"""小说与章节模型。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import NovelParseStatus
from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, json_type


class Novel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "novels"
    __table_args__ = (
        CheckConstraint(
            "parse_status IN ('UPLOADING','UPLOADED','PARSING','PARSED','FAILED')",
            name="novels_parse_status",
        ),
        Index(
            "idx_novels_project_created",
            "project_id",
            text("created_at DESC"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    media_object_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("media_objects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    parse_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=NovelParseStatus.UPLOADING.value,
        server_default=NovelParseStatus.UPLOADING.value,
    )
    parsed_text_hash: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    parsed_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    parsed_metadata: Mapped[dict] = mapped_column(
        json_type(), nullable=False, default=dict, server_default=text("'{}'")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class NovelChapter(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "novel_chapters"
    __table_args__ = (
        UniqueConstraint("novel_id", "seq", name="uq_novel_chapters_seq"),
        CheckConstraint("seq > 0", name="novel_chapters_seq"),
    )

    novel_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("novels.id", ondelete="RESTRICT"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )

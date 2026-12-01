"""用户、认证会话、模型配置与用户偏好。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CHAR,
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import DurationStrategy, UserStatus
from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE','DISABLED','PENDING')",
            name="users_status",
        ),
        Index("uq_users_phone", "phone", unique=True),
    )

    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=UserStatus.ACTIVE.value,
        server_default=UserStatus.ACTIVE.value,
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuthSession(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        Index("uq_auth_sessions_token_hash", "refresh_token_hash", unique=True),
        Index(
            "idx_auth_sessions_user_active",
            "user_id",
            "expires_at",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    refresh_token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    token_family_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replaced_by_session_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("auth_sessions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    ip_hash: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ModelConfig(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "model_configs"
    __table_args__ = (
        CheckConstraint("model_type IN ('LLM','IMAGE','VIDEO')", name="model_configs_type"),
        Index(
            "uq_model_configs_default_active",
            "user_id",
            "model_type",
            unique=True,
            postgresql_where=text("is_default AND deleted_at IS NULL"),
            sqlite_where=text("is_default = 1 AND deleted_at IS NULL"),
        ),
        Index(
            "uq_model_configs_enabled_active",
            "user_id",
            "model_type",
            unique=True,
            postgresql_where=text("enabled AND deleted_at IS NULL"),
            sqlite_where=text("enabled = 1 AND deleted_at IS NULL"),
        ),
        Index(
            "idx_model_configs_user_type",
            "user_id",
            "model_type",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model_type: Mapped[str] = mapped_column(String(16), nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    base_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    api_key_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    protocol_config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    last_test_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    last_test_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_test_error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UserPreference(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "user_preferences"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_user_preferences_user_id"),
        CheckConstraint(
            "default_episode_count BETWEEN 1 AND 60",
            name="preferences_episode_count",
        ),
        CheckConstraint(
            "default_episode_duration_sec BETWEEN 1 AND 3600",
            name="preferences_episode_duration",
        ),
        CheckConstraint(
            "default_shot_duration_sec BETWEEN 3 AND 30",
            name="preferences_shot_duration",
        ),
        CheckConstraint(
            "default_duration_strategy IN ('AI_ADAPTIVE','FIXED')",
            name="preferences_strategy",
        ),
        CheckConstraint(
            "script_revision_limit BETWEEN 0 AND 5",
            name="preferences_script_revision_limit",
        ),
        CheckConstraint(
            "episode_split_revision_limit BETWEEN 0 AND 5",
            name="preferences_episode_split_revision_limit",
        ),
        CheckConstraint(
            "storyboard_revision_limit BETWEEN 0 AND 5",
            name="preferences_storyboard_revision_limit",
        ),
        CheckConstraint(
            "analysis_depth IN ('FAST','STANDARD','DEEP')",
            name="preferences_analysis_depth",
        ),
        CheckConstraint(
            "analysis_max_chunks BETWEEN 1 AND 8",
            name="preferences_analysis_max_chunks",
        ),
        CheckConstraint(
            "transient_retry_limit BETWEEN 0 AND 3",
            name="preferences_transient_retry_limit",
        ),
        CheckConstraint(
            "retry_backoff_seconds BETWEEN 5 AND 120",
            name="preferences_retry_backoff",
        ),
        CheckConstraint(
            "video_segment_strategy IN ('AUTO','PREFER_5S','PREFER_10S')",
            name="preferences_video_segment_strategy",
        ),
        CheckConstraint(
            "asset_image_profile IN ('STANDARD','THREE_VIEW','SINGLE_VIEW')",
            name="preferences_asset_image_profile",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    default_aspect_ratio: Mapped[str] = mapped_column(
        String(16), nullable=False, default="9:16", server_default="9:16"
    )
    default_episode_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=20, server_default="20"
    )
    default_episode_duration_sec: Mapped[int] = mapped_column(
        Integer, nullable=False, default=90, server_default="90"
    )
    default_shot_duration_sec: Mapped[int] = mapped_column(
        Integer, nullable=False, default=15, server_default="15"
    )
    default_duration_strategy: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=DurationStrategy.AI_ADAPTIVE.value,
        server_default=DurationStrategy.AI_ADAPTIVE.value,
    )
    script_revision_limit: Mapped[int] = mapped_column(
        Integer, nullable=False, default=2, server_default="2"
    )
    episode_split_revision_limit: Mapped[int] = mapped_column(
        Integer, nullable=False, default=2, server_default="2"
    )
    storyboard_revision_limit: Mapped[int] = mapped_column(
        Integer, nullable=False, default=2, server_default="2"
    )
    analysis_depth: Mapped[str] = mapped_column(
        String(16), nullable=False, default="STANDARD", server_default="STANDARD"
    )
    analysis_max_chunks: Mapped[int] = mapped_column(
        Integer, nullable=False, default=5, server_default="5"
    )
    transient_retry_limit: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    retry_backoff_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=15, server_default="15"
    )
    video_segment_strategy: Mapped[str] = mapped_column(
        String(16), nullable=False, default="AUTO", server_default="AUTO"
    )
    asset_image_profile: Mapped[str] = mapped_column(
        String(24), nullable=False, default="STANDARD", server_default="STANDARD"
    )

"""User-customized prompt templates."""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class UserPromptTemplate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "user_prompt_templates"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "prompt_key",
            name="uq_user_prompt_templates_user_key",
        ),
        CheckConstraint("version > 0", name="user_prompt_templates_version"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    prompt_key: Mapped[str] = mapped_column(String(128), nullable=False)
    base_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

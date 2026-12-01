"""通用软删除与恢复基础能力。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import ConflictError, ResourceNotFound
from app.utils.datetime import ensure_utc, utc_now


class SoftDeleteService:
    """只处理单个资源的软删除/恢复，级联和引用规则由具体模块 Service 决定。"""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def soft_delete(
        self,
        model: type[Any],
        resource_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        owner_field: str = "user_id",
        deleted_by_field: str | None = None,
        deletion_batch_id: uuid.UUID | None = None,
        now: datetime | None = None,
    ) -> Any:
        entity = await self._load(model, resource_id, user_id, owner_field, include_deleted=False)
        current = now or utc_now()
        entity.deleted_at = current
        if deletion_batch_id is not None and hasattr(entity, "deletion_batch_id"):
            entity.deletion_batch_id = deletion_batch_id
        if deleted_by_field and hasattr(entity, deleted_by_field):
            setattr(entity, deleted_by_field, user_id)
        if hasattr(entity, "purge_after"):
            entity.purge_after = current + timedelta(days=self.settings.soft_delete_retention_days)
        await self.session.flush()
        return entity

    async def restore(
        self,
        model: type[Any],
        resource_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        owner_field: str = "user_id",
        now: datetime | None = None,
    ) -> Any:
        entity = await self._load(model, resource_id, user_id, owner_field, include_deleted=True)
        if entity.deleted_at is None:
            return entity
        current = now or utc_now()
        if getattr(entity, "purge_after", None) and ensure_utc(entity.purge_after) <= current:
            raise ConflictError(
                "资源已超过恢复保留期",
                ErrorCode.RESTORE_CONFLICT,
            )
        entity.deleted_at = None
        if hasattr(entity, "deleted_by"):
            entity.deleted_by = None
        if hasattr(entity, "deletion_batch_id"):
            entity.deletion_batch_id = None
        if hasattr(entity, "purge_after"):
            entity.purge_after = None
        try:
            await self.session.flush()
        except Exception as exc:
            raise ConflictError(
                "恢复时发生唯一键冲突",
                ErrorCode.RESTORE_CONFLICT,
            ) from exc
        return entity

    async def _load(
        self,
        model: type[Any],
        resource_id: uuid.UUID,
        user_id: uuid.UUID,
        owner_field: str,
        *,
        include_deleted: bool,
    ) -> Any:
        owner_column = getattr(model, owner_field)
        stmt = select(model).where(model.id == resource_id, owner_column == user_id)
        if not include_deleted:
            stmt = stmt.where(model.deleted_at.is_(None))
        entity = await self.session.scalar(stmt)
        if entity is None:
            raise ResourceNotFound("资源不存在")
        return entity

"""ModelConfig 数据访问。"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.user import ModelConfig, User


class ModelConfigRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list(
        self,
        user_id: uuid.UUID,
        *,
        model_type: str | None,
        offset: int,
        limit: int,
        include_internal: bool = True,
    ) -> tuple[list[ModelConfig], int]:
        filters = [ModelConfig.user_id == user_id, ModelConfig.deleted_at.is_(None)]
        if model_type:
            filters.append(ModelConfig.model_type == model_type)
        if not include_internal:
            filters.append(ModelConfig.provider != "mock")
        items = list(
            (
                await self.session.scalars(
                    select(ModelConfig)
                    .where(*filters)
                    .order_by(ModelConfig.model_type, ModelConfig.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(
            select(func.count()).select_from(ModelConfig).where(*filters)
        )
        return items, int(total or 0)

    async def get(
        self,
        config_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        include_deleted: bool = False,
    ) -> ModelConfig | None:
        filters = [ModelConfig.id == config_id, ModelConfig.user_id == user_id]
        if not include_deleted:
            filters.append(ModelConfig.deleted_at.is_(None))
        return await self.session.scalar(select(ModelConfig).where(*filters))

    async def clear_defaults(
        self,
        user_id: uuid.UUID,
        model_type: str,
        *,
        exclude_id: uuid.UUID | None = None,
    ) -> None:
        filters = [
            ModelConfig.user_id == user_id,
            ModelConfig.model_type == model_type,
            ModelConfig.deleted_at.is_(None),
            ModelConfig.is_default.is_(True),
        ]
        if exclude_id is not None:
            filters.append(ModelConfig.id != exclude_id)
        await self.session.execute(update(ModelConfig).where(*filters).values(is_default=False))

    async def clear_enabled(
        self,
        user_id: uuid.UUID,
        model_type: str,
        *,
        exclude_id: uuid.UUID | None = None,
    ) -> None:
        filters = [
            ModelConfig.user_id == user_id,
            ModelConfig.model_type == model_type,
            ModelConfig.deleted_at.is_(None),
            ModelConfig.enabled.is_(True),
        ]
        if exclude_id is not None:
            filters.append(ModelConfig.id != exclude_id)
        await self.session.execute(
            update(ModelConfig).where(*filters).values(enabled=False, is_default=False)
        )

    async def add(self, config: ModelConfig) -> None:
        self.session.add(config)
        await self.session.flush()

    async def lock_user(self, user_id: uuid.UUID) -> None:
        """Serialize same-user default changes without relying on SQLite row locks."""
        await self.session.scalar(select(User.id).where(User.id == user_id).with_for_update())

    async def commit(self) -> None:
        await self.session.commit()

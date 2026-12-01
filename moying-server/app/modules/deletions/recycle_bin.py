"""Recycle bin listing and detail assembly."""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import ResourceNotFound
from app.db.models.deletion import DeletionBatch
from app.db.models.media import MediaObject
from app.media.aigc_label_service import AIGCLabelService
from app.media.storage import StorageService
from app.modules.deletions.repository import DeletionRepository
from app.modules.deletions.schemas import (
    RecycleBinDetailOut,
    RecycleBinItemOut,
    RecycleBinResourceOut,
)
from app.modules.deletions.service import ResourceDeletionService
from app.utils.datetime import ensure_utc, utc_now


class RecycleBinService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        storage: StorageService,
    ) -> None:
        self.session = session
        self.settings = settings
        self.storage = storage
        self.repository = DeletionRepository(session)

    async def list(
        self,
        *,
        user_id: uuid.UUID,
        resource_type: str | None,
        project_id: uuid.UUID | None,
        keyword: str | None,
        status: str | None,
        offset: int,
        limit: int,
    ) -> tuple[list[RecycleBinItemOut], int]:
        rows, total = await self.repository.list_deleted_batches(
            user_id=user_id,
            resource_type=resource_type,
            project_id=project_id,
            keyword=keyword,
            status=status,
            now=utc_now(),
            offset=offset,
            limit=limit,
        )
        items = [await self._item_out(row, user_id) for row in rows]
        return items, total

    async def detail(
        self,
        *,
        user_id: uuid.UUID,
        batch_id: uuid.UUID,
    ) -> RecycleBinDetailOut:
        batch = await self.repository.get_deleted_batch(user_id, batch_id)
        if batch is None:
            raise ResourceNotFound("回收站记录不存在")
        item = await self._item_out(batch, user_id)
        resources = []
        for payload_item in batch.result_payload.get("items") or []:
            if not isinstance(payload_item, dict):
                continue
            try:
                resource_id = uuid.UUID(str(payload_item["resource_id"]))
            except (KeyError, TypeError, ValueError):
                continue
            resources.append(
                RecycleBinResourceOut(
                    resource_type=str(payload_item.get("resource_type") or "UNKNOWN"),
                    resource_id=resource_id,
                    cascade=bool(payload_item.get("cascade")),
                )
            )
        return RecycleBinDetailOut(**item.model_dump(), items=resources)

    async def _item_out(
        self,
        batch: DeletionBatch,
        user_id: uuid.UUID,
    ) -> RecycleBinItemOut:
        now = utc_now()
        purge_after = ensure_utc(batch.purge_after) if batch.purge_after else None
        remaining_seconds = (
            max(0, int((purge_after - now).total_seconds())) if purge_after else None
        )
        if purge_after is not None and purge_after <= now:
            status = "EXPIRED"
        elif purge_after is not None and purge_after <= now + timedelta(hours=24):
            status = "EXPIRING"
        else:
            status = "RECOVERABLE"
        blocked_reason = await ResourceDeletionService(
            self.session,
            self.settings,
        ).restore_block_reason(
            user_id=user_id,
            resource_type=batch.resource_type,
            resource_id=batch.resource_id,
        )
        return RecycleBinItemOut(
            batch_id=batch.id,
            root_resource_type=batch.resource_type,
            root_resource_id=batch.resource_id,
            root_name=batch.root_name or f"已删除资源 {str(batch.resource_id)[:8]}",
            project_id=batch.project_id,
            project_name=batch.project_name,
            thumbnail_url=await self._thumbnail_url(batch.thumbnail_media_object_id),
            deleted_at=batch.completed_at or batch.requested_at,
            purge_after=purge_after,
            remaining_seconds=remaining_seconds,
            item_counts=batch.item_counts or {},
            deleted_by=batch.deleted_by,
            restorable=blocked_reason is None,
            blocked_reason=blocked_reason,
            status=status,
        )

    async def _thumbnail_url(self, media_id: uuid.UUID | None) -> str | None:
        if media_id is None:
            return None
        media = await self.session.get(MediaObject, media_id)
        if media is None or not AIGCLabelService.is_downloadable(media):
            return None
        try:
            return self.storage.presign_download(media.storage_key).url
        except Exception:
            return None

"""MediaObject 引用扫描与物理清理保护。"""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import MediaObjectStatus
from app.db.models.asset import AssetVersion
from app.db.models.media import MediaObject
from app.db.models.novel import Novel
from app.db.models.video import EpisodeVideo, VideoSegment
from app.media.storage import StorageService
from app.utils.datetime import utc_now


class MediaReferenceService:
    """物理删除前同时检查当前引用、历史引用和派生关系。"""

    def __init__(self, session: AsyncSession, storage: StorageService) -> None:
        self.session = session
        self.storage = storage

    async def is_referenced(self, media_object_id: uuid.UUID) -> bool:
        checks = (
            select(Novel.id).where(Novel.media_object_id == media_object_id),
            select(AssetVersion.id).where(AssetVersion.media_object_id == media_object_id),
            select(VideoSegment.id).where(VideoSegment.media_object_id == media_object_id),
            select(EpisodeVideo.id).where(EpisodeVideo.media_object_id == media_object_id),
            select(MediaObject.id).where(
                MediaObject.derived_from_media_object_id == media_object_id
            ),
        )
        for statement in checks:
            if await self.session.scalar(statement.limit(1)) is not None:
                return True
        return False

    async def reference_count(self, media_object_id: uuid.UUID) -> int:
        checks = (
            select(func.count(Novel.id)).where(Novel.media_object_id == media_object_id),
            select(func.count(AssetVersion.id)).where(
                AssetVersion.media_object_id == media_object_id
            ),
            select(func.count(VideoSegment.id)).where(
                VideoSegment.media_object_id == media_object_id
            ),
            select(func.count(EpisodeVideo.id)).where(
                EpisodeVideo.media_object_id == media_object_id
            ),
            select(func.count(MediaObject.id)).where(
                MediaObject.derived_from_media_object_id == media_object_id
            ),
        )
        total = 0
        for statement in checks:
            total += int(await self.session.scalar(statement) or 0)
        return total

    async def purge_delete_pending(self, *, limit: int = 100) -> dict[str, int]:
        media_rows = list(
            (
                await self.session.scalars(
                    select(MediaObject)
                    .where(
                        MediaObject.status == MediaObjectStatus.DELETE_PENDING.value,
                        or_(
                            MediaObject.deleted_at.is_(None),
                            MediaObject.deleted_at <= utc_now(),
                        ),
                    )
                    .order_by(MediaObject.updated_at.asc())
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            ).all()
        )
        deleted = 0
        protected = 0
        for media in media_rows:
            if await self.is_referenced(media.id):
                protected += 1
                continue
            await asyncio.to_thread(self.storage.delete, media.storage_key)
            media.status = MediaObjectStatus.DELETED.value
            deleted += 1
        if media_rows:
            await self.session.commit()
        return {"deleted": deleted, "protected": protected}

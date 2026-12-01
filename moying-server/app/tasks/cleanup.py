"""Maintenance 软删除、媒体、Checkpoint 与临时文件清理。"""

from __future__ import annotations

import asyncio
import os
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.constants import MediaObjectStatus
from app.db.models.asset import Asset, AssetVersion
from app.db.models.media import MediaObject
from app.db.models.novel import Novel
from app.db.models.project import Project
from app.db.models.video import EpisodeVideo, VideoSegment
from app.db.models.workflow import GraphRun
from app.media.reference_service import MediaReferenceService
from app.media.storage import StorageService
from app.utils.datetime import utc_now


class MaintenanceCleanupService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        storage: StorageService,
    ) -> None:
        self.session = session
        self.settings = settings
        self.storage = storage

    async def run(self) -> dict[str, int]:
        marked = await self.mark_expired_media_pending()
        purged = await MediaReferenceService(self.session, self.storage).purge_delete_pending(
            limit=self.settings.maintenance_batch_size
        )
        checkpoints = await self.clear_expired_checkpoints()
        temp_files = await self.cleanup_temp_files()
        return {
            "media_pending": marked,
            "media_deleted": purged["deleted"],
            "media_protected": purged["protected"],
            "checkpoints": checkpoints,
            "temp_files": temp_files,
        }

    async def mark_expired_media_pending(self) -> int:
        now = utc_now()
        media_ids: set = set()
        queries = (
            select(AssetVersion.media_object_id)
            .join(Asset, Asset.id == AssetVersion.asset_id)
            .where(
                Asset.purge_after.is_not(None),
                Asset.purge_after <= now,
                AssetVersion.media_object_id.is_not(None),
            ),
            select(VideoSegment.media_object_id).where(
                VideoSegment.purge_after.is_not(None),
                VideoSegment.purge_after <= now,
                VideoSegment.media_object_id.is_not(None),
            ),
            select(EpisodeVideo.media_object_id).where(
                EpisodeVideo.purge_after.is_not(None),
                EpisodeVideo.purge_after <= now,
                EpisodeVideo.media_object_id.is_not(None),
            ),
            select(Novel.media_object_id)
            .join(Project, Project.id == Novel.project_id)
            .where(
                Project.purge_after.is_not(None),
                Project.purge_after <= now,
            ),
        )
        for query in queries:
            media_ids.update(value for value in (await self.session.scalars(query)).all() if value)
        if not media_ids:
            return 0
        rows = list(
            (
                await self.session.scalars(
                    select(MediaObject).where(
                        MediaObject.id.in_(media_ids),
                        MediaObject.status.notin_(
                            [
                                MediaObjectStatus.DELETED.value,
                                MediaObjectStatus.DELETE_PENDING.value,
                            ]
                        ),
                    )
                )
            ).all()
        )
        for media in rows:
            media.status = MediaObjectStatus.DELETE_PENDING.value
            media.deleted_at = media.deleted_at or now
        if rows:
            await self.session.commit()
        return len(rows)

    async def clear_expired_checkpoints(self) -> int:
        threshold = utc_now() - timedelta(days=self.settings.checkpoint_retention_days)
        result = await self.session.execute(
            update(GraphRun)
            .where(
                GraphRun.checkpoint_ref.is_not(None),
                GraphRun.created_at < threshold,
            )
            .values(checkpoint_ref=None)
        )
        await self.session.commit()
        return int(result.rowcount or 0)

    async def cleanup_temp_files(self) -> int:
        return await asyncio.to_thread(self._cleanup_temp_files_sync)

    def _cleanup_temp_files_sync(self) -> int:
        root = self.settings.media_temp_dir.resolve()
        if not root.exists():
            return 0
        threshold = utc_now().timestamp() - self.settings.temp_file_retention_hours * 3600
        removed = 0
        for current, _dirs, files in os.walk(root):
            base = Path(current)
            for filename in files:
                path = (base / filename).resolve()
                if not path.is_relative_to(root) or path.is_symlink():
                    continue
                try:
                    if path.stat().st_mtime < threshold:
                        path.unlink(missing_ok=True)
                        removed += 1
                except OSError:
                    continue
        return removed

"""Recoverable-only deletion batches and their physical resource cleanup."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import MediaObjectStatus
from app.core.error_codes import ErrorCode
from app.core.logging import get_logger
from app.db.models.asset import Asset, AssetVersion, ShotAssetRelation
from app.db.models.cost import CostRecord
from app.db.models.deletion import DeletionBatch
from app.db.models.episode import Episode, EpisodeVersion
from app.db.models.event import SSEEvent
from app.db.models.job import Job, JobAttempt, ProviderTask
from app.db.models.media import MediaObject
from app.db.models.novel import Novel, NovelChapter
from app.db.models.project import Project
from app.db.models.script import Script, ScriptVersion
from app.db.models.shot import Shot, ShotVersion
from app.db.models.video import EpisodeVideo, VideoGenerationBatch, VideoSegment
from app.db.models.workflow import GraphRun
from app.media.reference_service import MediaReferenceService
from app.media.storage import StorageService
from app.modules.deletions.repository import DeletionRepository
from app.modules.deletions.schemas import (
    PermanentDeleteBatchResult,
    PermanentDeleteItemResult,
    PermanentDeleteSummary,
)
from app.utils.datetime import utc_now

logger = get_logger(__name__)


@dataclass
class _PurgeScope:
    project_ids: set[uuid.UUID] = field(default_factory=set)
    novel_ids: set[uuid.UUID] = field(default_factory=set)
    script_ids: set[uuid.UUID] = field(default_factory=set)
    script_version_ids: set[uuid.UUID] = field(default_factory=set)
    episode_ids: set[uuid.UUID] = field(default_factory=set)
    episode_version_ids: set[uuid.UUID] = field(default_factory=set)
    shot_ids: set[uuid.UUID] = field(default_factory=set)
    shot_version_ids: set[uuid.UUID] = field(default_factory=set)
    asset_ids: set[uuid.UUID] = field(default_factory=set)
    asset_version_ids: set[uuid.UUID] = field(default_factory=set)
    video_batch_ids: set[uuid.UUID] = field(default_factory=set)
    video_segment_ids: set[uuid.UUID] = field(default_factory=set)
    episode_video_ids: set[uuid.UUID] = field(default_factory=set)
    job_ids: set[uuid.UUID] = field(default_factory=set)
    provider_task_ids: set[uuid.UUID] = field(default_factory=set)
    media_ids: set[uuid.UUID] = field(default_factory=set)


class PermanentDeletionService:
    def __init__(self, session: AsyncSession, storage: StorageService) -> None:
        self.session = session
        self.storage = storage
        self.repository = DeletionRepository(session)

    async def purge_batches(
        self,
        *,
        user_id: uuid.UUID,
        batch_ids: list[uuid.UUID],
        commit: bool = True,
    ) -> tuple[PermanentDeleteBatchResult, dict[uuid.UUID, str]]:
        batches = list(
            (
                await self.session.scalars(
                    select(DeletionBatch)
                    .where(
                        DeletionBatch.user_id == user_id,
                        DeletionBatch.id.in_(batch_ids),
                        DeletionBatch.status == "DELETED",
                    )
                    .with_for_update(skip_locked=True)
                )
            ).all()
        )
        by_id = {batch.id: batch for batch in batches}
        ordered = sorted(
            batches,
            key=lambda item: (
                0 if item.resource_type == "PROJECT" else 1,
                batch_ids.index(item.id),
            ),
        )
        results: dict[uuid.UUID, PermanentDeleteItemResult] = {}
        media_files: dict[uuid.UUID, str] = {}

        for batch in ordered:
            try:
                async with self.session.begin_nested():
                    item, keys = await self._purge_batch(batch, user_id)
                results[batch.id] = item
                media_files.update(keys)
            except Exception:
                logger.exception(
                    "permanent_delete_batch_failed",
                    batch_id=str(batch.id),
                    resource_type=batch.resource_type,
                    resource_id=str(batch.resource_id),
                )
                results[batch.id] = PermanentDeleteItemResult(
                    batch_id=batch.id,
                    root_resource_type=batch.resource_type,
                    root_resource_id=batch.resource_id,
                    status="REJECTED",
                    message="永久删除失败，请稍后重试",
                    error_code=ErrorCode.INTERNAL_ERROR,
                )

        items: list[PermanentDeleteItemResult] = []
        for batch_id in batch_ids:
            item = results.get(batch_id)
            if item is None:
                missing = by_id.get(batch_id)
                item = PermanentDeleteItemResult(
                    batch_id=batch_id,
                    root_resource_type=missing.resource_type if missing else None,
                    root_resource_id=missing.resource_id if missing else None,
                    status="REJECTED",
                    message="回收站记录不存在或已删除",
                    error_code=ErrorCode.RESOURCE_NOT_FOUND,
                )
            items.append(item)

        result = PermanentDeleteBatchResult(
            items=items,
            summary=PermanentDeleteSummary(
                total_count=len(items),
                deleted_count=sum(item.status == "DELETED" for item in items),
                rejected_count=sum(item.status == "REJECTED" for item in items),
            ),
        )
        if commit:
            await self.session.commit()
            await self.cleanup_storage(media_files)
        return result, media_files

    async def purge_one(
        self,
        *,
        user_id: uuid.UUID,
        batch_id: uuid.UUID,
        commit: bool = True,
    ) -> PermanentDeleteItemResult:
        result, media_files = await self.purge_batches(
            user_id=user_id,
            batch_ids=[batch_id],
            commit=False,
        )
        item = result.items[0]
        if commit:
            await self.session.commit()
            if item.status == "DELETED":
                await self.cleanup_storage(media_files)
        return item

    async def cleanup_storage(self, media_files: dict[uuid.UUID, str]) -> int:
        failed = 0
        deleted_ids: set[uuid.UUID] = set()
        for media_id, storage_key in media_files.items():
            try:
                await asyncio.to_thread(self.storage.delete, storage_key)
            except Exception:
                failed += 1
                logger.exception(
                    "permanent_delete_storage_cleanup_failed",
                    media_object_id=str(media_id),
                    storage_key=storage_key,
                )
            else:
                deleted_ids.add(media_id)
        if deleted_ids:
            await self.session.execute(
                delete(MediaObject).where(
                    MediaObject.id.in_(deleted_ids),
                    MediaObject.status == MediaObjectStatus.DELETE_PENDING.value,
                )
            )
            await self.session.commit()
        return failed

    async def _purge_batch(
        self,
        batch: DeletionBatch,
        user_id: uuid.UUID,
    ) -> tuple[PermanentDeleteItemResult, dict[uuid.UUID, str]]:
        root = await self.repository.get_owned(user_id, batch.resource_type, batch.resource_id)
        if root is None:
            await self.session.execute(
                delete(DeletionBatch).where(
                    DeletionBatch.id == batch.id,
                    DeletionBatch.user_id == user_id,
                )
            )
            return (
                PermanentDeleteItemResult(
                    batch_id=batch.id,
                    root_resource_type=batch.resource_type,
                    root_resource_id=batch.resource_id,
                    status="DELETED",
                    message="回收站记录已清理",
                ),
                {},
            )

        scope = await self._collect_scope(batch.resource_type, root)
        media_files = await self._purge_scope(scope, user_id=user_id, batch=batch)
        return (
            PermanentDeleteItemResult(
                batch_id=batch.id,
                root_resource_type=batch.resource_type,
                root_resource_id=batch.resource_id,
                status="DELETED",
                message="已永久删除",
                media_deleted=len(media_files),
            ),
            media_files,
        )

    async def _collect_scope(self, resource_type: str, root) -> _PurgeScope:
        scope = _PurgeScope()
        if resource_type == "PROJECT":
            scope.project_ids.add(root.id)
            scope.novel_ids.update(
                await self._ids(select(Novel.id).where(Novel.project_id == root.id))
            )
            scope.script_ids.update(
                await self._ids(select(Script.id).where(Script.project_id == root.id))
            )
            scope.episode_ids.update(
                await self._ids(select(Episode.id).where(Episode.project_id == root.id))
            )
            scope.shot_ids.update(
                await self._ids(select(Shot.id).where(Shot.project_id == root.id))
            )
            scope.asset_ids.update(
                await self._ids(select(Asset.id).where(Asset.project_id == root.id))
            )
            scope.video_batch_ids.update(
                await self._ids(
                    select(VideoGenerationBatch.id).where(
                        VideoGenerationBatch.project_id == root.id
                    )
                )
            )
            scope.video_segment_ids.update(
                await self._ids(select(VideoSegment.id).where(VideoSegment.project_id == root.id))
            )
            scope.episode_video_ids.update(
                await self._ids(select(EpisodeVideo.id).where(EpisodeVideo.project_id == root.id))
            )
        elif resource_type == "SCRIPT":
            scope.script_ids.add(root.id)
            scope.episode_ids.update(
                await self._ids(select(Episode.id).where(Episode.script_id == root.id))
            )
        elif resource_type == "EPISODE":
            scope.episode_ids.add(root.id)
        elif resource_type == "SHOT":
            scope.shot_ids.add(root.id)
        elif resource_type == "ASSET":
            scope.asset_ids.add(root.id)
        elif resource_type == "VIDEO_GENERATION_BATCH":
            scope.video_batch_ids.add(root.id)
        elif resource_type == "VIDEO_SEGMENT":
            scope.video_segment_ids.add(root.id)
        elif resource_type == "EPISODE_VIDEO":
            scope.episode_video_ids.add(root.id)

        await self._expand_episode_scope(scope)
        await self._expand_version_scope(scope)
        await self._collect_jobs_and_media(scope)
        return scope

    async def _expand_episode_scope(self, scope: _PurgeScope) -> None:
        if scope.episode_ids:
            scope.shot_ids.update(
                await self._ids(select(Shot.id).where(Shot.episode_id.in_(scope.episode_ids)))
            )
            scope.video_batch_ids.update(
                await self._ids(
                    select(VideoGenerationBatch.id).where(
                        VideoGenerationBatch.episode_id.in_(scope.episode_ids)
                    )
                )
            )
            scope.video_segment_ids.update(
                await self._ids(
                    select(VideoSegment.id).where(VideoSegment.episode_id.in_(scope.episode_ids))
                )
            )
            scope.episode_video_ids.update(
                await self._ids(
                    select(EpisodeVideo.id).where(EpisodeVideo.episode_id.in_(scope.episode_ids))
                )
            )
        if scope.shot_ids:
            scope.video_segment_ids.update(
                await self._ids(
                    select(VideoSegment.id).where(VideoSegment.shot_id.in_(scope.shot_ids))
                )
            )
        if scope.video_batch_ids:
            scope.video_segment_ids.update(
                await self._ids(
                    select(VideoSegment.id).where(
                        VideoSegment.generation_batch_id.in_(scope.video_batch_ids)
                    )
                )
            )
            scope.episode_video_ids.update(
                await self._ids(
                    select(EpisodeVideo.id).where(
                        EpisodeVideo.generation_batch_id.in_(scope.video_batch_ids)
                    )
                )
            )

    async def _expand_version_scope(self, scope: _PurgeScope) -> None:
        if scope.script_ids:
            scope.script_version_ids.update(
                await self._ids(
                    select(ScriptVersion.id).where(ScriptVersion.script_id.in_(scope.script_ids))
                )
            )
        if scope.episode_ids:
            scope.episode_version_ids.update(
                await self._ids(
                    select(EpisodeVersion.id).where(
                        EpisodeVersion.episode_id.in_(scope.episode_ids)
                    )
                )
            )
        if scope.shot_ids:
            scope.shot_version_ids.update(
                await self._ids(
                    select(ShotVersion.id).where(ShotVersion.shot_id.in_(scope.shot_ids))
                )
            )
        if scope.asset_ids:
            scope.asset_version_ids.update(
                await self._ids(
                    select(AssetVersion.id).where(AssetVersion.asset_id.in_(scope.asset_ids))
                )
            )

    async def _collect_jobs_and_media(self, scope: _PurgeScope) -> None:
        if scope.project_ids:
            scope.job_ids.update(
                await self._ids(select(Job.id).where(Job.project_id.in_(scope.project_ids)))
            )
        if scope.video_batch_ids:
            scope.job_ids.update(
                await self._ids(
                    select(VideoGenerationBatch.job_id).where(
                        VideoGenerationBatch.id.in_(scope.video_batch_ids),
                        VideoGenerationBatch.job_id.is_not(None),
                    )
                )
            )
        if scope.job_ids:
            scope.provider_task_ids.update(
                await self._ids(
                    select(ProviderTask.id).where(ProviderTask.job_id.in_(scope.job_ids))
                )
            )
        if scope.asset_version_ids:
            scope.media_ids.update(
                await self._ids(
                    select(AssetVersion.media_object_id).where(
                        AssetVersion.id.in_(scope.asset_version_ids),
                        AssetVersion.media_object_id.is_not(None),
                    )
                )
            )
        if scope.video_segment_ids:
            scope.media_ids.update(
                await self._ids(
                    select(VideoSegment.media_object_id).where(
                        VideoSegment.id.in_(scope.video_segment_ids),
                        VideoSegment.media_object_id.is_not(None),
                    )
                )
            )
        if scope.episode_video_ids:
            scope.media_ids.update(
                await self._ids(
                    select(EpisodeVideo.media_object_id).where(
                        EpisodeVideo.id.in_(scope.episode_video_ids),
                        EpisodeVideo.media_object_id.is_not(None),
                    )
                )
            )
        if scope.novel_ids:
            scope.media_ids.update(
                await self._ids(select(Novel.media_object_id).where(Novel.id.in_(scope.novel_ids)))
            )
        if scope.project_ids:
            scope.media_ids.update(
                await self._ids(
                    select(MediaObject.id).where(MediaObject.project_id.in_(scope.project_ids))
                )
            )

    async def _purge_scope(
        self,
        scope: _PurgeScope,
        *,
        user_id: uuid.UUID,
        batch: DeletionBatch,
    ) -> dict[uuid.UUID, str]:
        if scope.project_ids:
            await self.session.execute(
                delete(SSEEvent).where(
                    or_(
                        SSEEvent.project_id.in_(scope.project_ids),
                        SSEEvent.job_id.in_(scope.job_ids),
                    )
                )
            )
            await self.session.execute(
                delete(CostRecord).where(
                    or_(
                        CostRecord.project_id.in_(scope.project_ids),
                        CostRecord.job_id.in_(scope.job_ids),
                        CostRecord.provider_task_id.in_(scope.provider_task_ids),
                    )
                )
            )
            if scope.job_ids:
                await self.session.execute(
                    update(Job)
                    .where(
                        or_(
                            Job.id.in_(scope.job_ids),
                            Job.parent_job_id.in_(scope.job_ids),
                            Job.retry_resolved_by_job_id.in_(scope.job_ids),
                        )
                    )
                    .values(parent_job_id=None, retry_resolved_by_job_id=None)
                )
                await self.session.execute(
                    delete(GraphRun).where(GraphRun.job_id.in_(scope.job_ids))
                )
                await self.session.execute(
                    delete(JobAttempt).where(JobAttempt.job_id.in_(scope.job_ids))
                )

        if scope.shot_ids or scope.asset_ids or scope.asset_version_ids:
            await self.session.execute(
                delete(ShotAssetRelation).where(
                    or_(
                        ShotAssetRelation.shot_id.in_(scope.shot_ids),
                        ShotAssetRelation.shot_version_id.in_(scope.shot_version_ids),
                        ShotAssetRelation.asset_id.in_(scope.asset_ids),
                        ShotAssetRelation.asset_version_id.in_(scope.asset_version_ids),
                    )
                )
            )
        if scope.video_segment_ids:
            await self.session.execute(
                update(VideoSegment)
                .where(
                    or_(
                        VideoSegment.id.in_(scope.video_segment_ids),
                        VideoSegment.reused_from_segment_id.in_(scope.video_segment_ids),
                    )
                )
                .values(reused_from_segment_id=None)
            )
            await self.session.execute(
                delete(VideoSegment).where(VideoSegment.id.in_(scope.video_segment_ids))
            )
        if scope.episode_video_ids:
            await self.session.execute(
                delete(EpisodeVideo).where(EpisodeVideo.id.in_(scope.episode_video_ids))
            )
        if scope.video_batch_ids:
            await self.session.execute(
                update(VideoGenerationBatch)
                .where(
                    or_(
                        VideoGenerationBatch.id.in_(scope.video_batch_ids),
                        VideoGenerationBatch.retry_of_batch_id.in_(scope.video_batch_ids),
                    )
                )
                .values(retry_of_batch_id=None)
            )
            await self.session.execute(
                delete(VideoGenerationBatch).where(
                    VideoGenerationBatch.id.in_(scope.video_batch_ids)
                )
            )
        if scope.shot_version_ids:
            await self.session.execute(
                delete(ShotVersion).where(ShotVersion.id.in_(scope.shot_version_ids))
            )
        if scope.shot_ids:
            await self.session.execute(delete(Shot).where(Shot.id.in_(scope.shot_ids)))
        if scope.asset_version_ids:
            await self.session.execute(
                delete(AssetVersion).where(AssetVersion.id.in_(scope.asset_version_ids))
            )
        if scope.asset_ids:
            await self.session.execute(delete(Asset).where(Asset.id.in_(scope.asset_ids)))
        if scope.script_ids:
            await self.session.execute(
                update(Asset)
                .where(Asset.source_script_id.in_(scope.script_ids))
                .values(source_script_id=None)
            )
        if scope.episode_version_ids:
            await self.session.execute(
                delete(EpisodeVersion).where(EpisodeVersion.id.in_(scope.episode_version_ids))
            )
        if scope.episode_ids:
            await self.session.execute(delete(Episode).where(Episode.id.in_(scope.episode_ids)))
        if scope.script_version_ids:
            await self.session.execute(
                delete(ScriptVersion).where(ScriptVersion.id.in_(scope.script_version_ids))
            )
        if scope.script_ids:
            await self.session.execute(delete(Script).where(Script.id.in_(scope.script_ids)))
        if scope.novel_ids:
            await self.session.execute(
                delete(NovelChapter).where(NovelChapter.novel_id.in_(scope.novel_ids))
            )
            await self.session.execute(delete(Novel).where(Novel.id.in_(scope.novel_ids)))
        if scope.provider_task_ids:
            await self.session.execute(
                delete(ProviderTask).where(ProviderTask.id.in_(scope.provider_task_ids))
            )
        if scope.job_ids:
            await self.session.execute(delete(Job).where(Job.id.in_(scope.job_ids)))

        media_files = await self._purge_media(scope)
        if scope.project_ids:
            await self.session.execute(delete(Project).where(Project.id.in_(scope.project_ids)))
            await self.session.execute(
                delete(DeletionBatch).where(
                    DeletionBatch.user_id == user_id,
                    DeletionBatch.project_id.in_(scope.project_ids),
                )
            )
        else:
            await self.session.execute(
                delete(DeletionBatch).where(
                    DeletionBatch.id == batch.id,
                    DeletionBatch.user_id == user_id,
                )
            )
        return media_files

    async def _purge_media(self, scope: _PurgeScope) -> dict[uuid.UUID, str]:
        if not scope.media_ids:
            return {}
        if scope.project_ids:
            await self.session.execute(
                update(MediaObject)
                .where(MediaObject.id.in_(scope.media_ids))
                .values(project_id=None)
            )
        await self.session.execute(
            update(MediaObject)
            .where(
                MediaObject.id.in_(scope.media_ids),
                MediaObject.derived_from_media_object_id.in_(scope.media_ids),
            )
            .values(derived_from_media_object_id=None)
        )
        references = MediaReferenceService(self.session, self.storage)
        deletable: set[uuid.UUID] = set()
        for media_id in scope.media_ids:
            if await references.reference_count(media_id) == 0:
                deletable.add(media_id)
        if not deletable:
            return {}
        media_files = {
            media.id: media.storage_key
            for media in (
                await self.session.scalars(select(MediaObject).where(MediaObject.id.in_(deletable)))
            ).all()
        }
        await self.session.execute(
            update(MediaObject)
            .where(MediaObject.id.in_(deletable))
            .values(
                status=MediaObjectStatus.DELETE_PENDING.value,
                deleted_at=utc_now(),
            )
        )
        return media_files

    async def _ids(self, statement) -> set[uuid.UUID]:
        return {value for value in (await self.session.scalars(statement)).all() if value}

"""统一资源删除矩阵、删除批次、恢复和 PENDING 续办。"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.common import DeleteResult, RestoreResult
from app.core.config import Settings
from app.core.constants import DeleteStatus, JobStatus, MediaObjectStatus, RestoreStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError, ConflictError, ResourceNotFound
from app.db.models.asset import Asset, AssetVersion
from app.db.models.deletion import DeletionBatch
from app.db.models.episode import Episode
from app.db.models.job import Job
from app.db.models.media import MediaObject
from app.db.models.novel import Novel
from app.db.models.project import Project
from app.db.models.script import Script
from app.db.models.shot import Shot
from app.db.models.video import EpisodeVideo, VideoGenerationBatch, VideoSegment
from app.modules.assets.repository import AssetRepository
from app.modules.deletions.repository import DeletionRepository
from app.modules.deletions.results import (
    deleted_result,
    pending_payload,
    rejected_restore_result,
    rejected_result,
    restored_result,
    scope_results,
)
from app.modules.deletions.schemas import (
    BatchDeleteRequest,
    BatchDeleteResult,
    BatchDeleteSummary,
    BatchRestoreRequest,
    BatchRestoreResult,
    BatchRestoreSummary,
    ResourceDeleteType,
)
from app.modules.jobs.service import JobService
from app.realtime.event_bus import RedisEventBus
from app.utils.datetime import ensure_utc, utc_now


class ResourceDeletionService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        event_bus: RedisEventBus | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.event_bus = event_bus
        self.repository = DeletionRepository(session)
        self._events: list[Any] = []

    async def delete_one(
        self,
        *,
        user_id: uuid.UUID,
        resource_type: ResourceDeleteType,
        resource_id: uuid.UUID,
        confirm_preserve_references: bool = False,
    ) -> DeleteResult:
        items = await self._delete_root(
            user_id=user_id,
            resource_type=resource_type,
            resource_id=resource_id,
            confirm_preserve_references=confirm_preserve_references,
        )
        await self.session.commit()
        await self._notify()
        return items[0]

    async def delete_batch(
        self,
        *,
        user_id: uuid.UUID,
        payload: BatchDeleteRequest,
        commit: bool = True,
    ) -> BatchDeleteResult:
        results: list[DeleteResult] = []
        for item in payload.items:
            try:
                async with self.session.begin_nested():
                    results.extend(
                        await self._delete_root(
                            user_id=user_id,
                            resource_type=item.resource_type,
                            resource_id=item.resource_id,
                            confirm_preserve_references=item.confirm_preserve_references,
                        )
                    )
            except Exception as exc:
                results.append(rejected_result(item, exc))
        result = BatchDeleteResult(
            items=results,
            summary=BatchDeleteSummary(
                total_count=len(results),
                deleted_count=sum(item.status == DeleteStatus.DELETED for item in results),
                rejected_count=sum(item.status == DeleteStatus.REJECTED for item in results),
                pending_count=sum(item.status == DeleteStatus.PENDING for item in results),
            ),
        )
        if commit:
            await self.session.commit()
            await self._notify()
        return result

    async def notify_after_commit(self) -> None:
        await self._notify()

    async def resume_pending(self, *, limit: int = 50) -> dict[str, int]:
        batches = list(
            (
                await self.session.scalars(
                    select(DeletionBatch)
                    .where(DeletionBatch.status == DeleteStatus.PENDING.value)
                    .order_by(DeletionBatch.requested_at.asc())
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            ).all()
        )
        completed = 0
        waiting = 0
        for batch in batches:
            root = await self.repository.get_owned(
                batch.user_id,
                batch.resource_type,
                batch.resource_id,
            )
            if root is None:
                batch.status = DeleteStatus.REJECTED.value
                batch.completed_at = utc_now()
                batch.result_payload = {
                    **batch.result_payload,
                    "error_code": ErrorCode.RESOURCE_NOT_FOUND,
                }
                continue
            jobs = await self.repository.active_jobs(
                batch.user_id,
                batch.resource_type,
                root,
            )
            if jobs:
                await self._request_job_cancellation(jobs, batch.user_id)
                waiting += 1
                continue
            scope = await self.repository.scope(batch.resource_type, root)
            await self._apply_soft_delete(scope, batch.user_id, batch.id)
            await self._populate_snapshot(
                batch,
                resource_type=batch.resource_type,
                root=root,
                scope=scope,
                user_id=batch.user_id,
            )
            batch.status = DeleteStatus.DELETED.value
            batch.completed_at = utc_now()
            batch.purge_after = utc_now() + timedelta(days=self.settings.soft_delete_retention_days)
            batch.result_payload = pending_payload(
                batch.resource_type,
                batch.resource_id,
                batch.id,
                DeleteStatus.DELETED,
                scope,
            )
            completed += 1
        if batches:
            await self.session.commit()
            await self._notify()
        return {"completed": completed, "waiting": waiting}

    async def restore_one(
        self,
        *,
        user_id: uuid.UUID,
        resource_type: ResourceDeleteType,
        resource_id: uuid.UUID,
    ) -> RestoreResult:
        result = await self.restore_one_in_transaction(
            user_id=user_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        await self.session.commit()
        return result

    async def batch_restore(
        self,
        *,
        user_id: uuid.UUID,
        payload: BatchRestoreRequest,
        commit: bool = True,
    ) -> BatchRestoreResult:
        results: list[RestoreResult] = []
        for item in payload.items:
            try:
                async with self.session.begin_nested():
                    results.append(
                        await self.restore_one_in_transaction(
                            user_id=user_id,
                            resource_type=item.resource_type,
                            resource_id=item.resource_id,
                        )
                    )
            except Exception as exc:
                results.append(rejected_restore_result(item, exc))
        result = BatchRestoreResult(
            items=results,
            summary=BatchRestoreSummary(
                total_count=len(results),
                restored_count=sum(item.status == RestoreStatus.RESTORED for item in results),
                rejected_count=sum(item.status == RestoreStatus.REJECTED for item in results),
                pending_count=sum(item.status == RestoreStatus.PENDING for item in results),
            ),
        )
        if commit:
            await self.session.commit()
        return result

    async def restore_block_reason(
        self,
        *,
        user_id: uuid.UUID,
        resource_type: ResourceDeleteType,
        resource_id: uuid.UUID,
    ) -> str | None:
        root = await self.repository.get_owned(user_id, resource_type, resource_id)
        if root is None:
            return "资源记录不存在"
        purge_after = getattr(root, "purge_after", None)
        if purge_after is not None and ensure_utc(purge_after) <= utc_now():
            return "资源已超过恢复保留期"
        if getattr(root, "deleted_at", None) is None:
            return "资源未删除"
        try:
            await self._validate_restore_parents(resource_type, root)
        except AppError as exc:
            return exc.message
        return None

    async def restore_one_in_transaction(
        self,
        *,
        user_id: uuid.UUID,
        resource_type: ResourceDeleteType,
        resource_id: uuid.UUID,
    ) -> RestoreResult:
        root = await self.repository.get_owned(user_id, resource_type, resource_id)
        if root is None:
            raise ResourceNotFound("资源不存在")
        if getattr(root, "deleted_at", None) is None:
            return restored_result(root, resource_type, "资源未删除")
        if getattr(root, "purge_after", None) and ensure_utc(root.purge_after) <= utc_now():
            raise ConflictError("资源已超过恢复保留期", ErrorCode.RESTORE_CONFLICT)
        await self._validate_restore_parents(resource_type, root)
        batch_id = getattr(root, "deletion_batch_id", None)
        deleted_at = root.deleted_at
        scope = await self._restore_scope(resource_type, root, batch_id)
        for _kind, item in scope:
            if hasattr(item, "deleted_at"):
                item.deleted_at = None
            if hasattr(item, "deleted_by"):
                item.deleted_by = None
            if hasattr(item, "deletion_batch_id"):
                item.deletion_batch_id = None
            if hasattr(item, "purge_after"):
                item.purge_after = None
        if resource_type == "PROJECT":
            novels = (
                await self.session.scalars(
                    select(Novel).where(
                        Novel.project_id == root.id,
                        Novel.deleted_at == deleted_at,
                    )
                )
            ).all()
            for novel in novels:
                novel.deleted_at = None
        try:
            await self.session.flush()
        except Exception as exc:
            raise ConflictError(
                "恢复时发生唯一键冲突",
                ErrorCode.RESTORE_CONFLICT,
            ) from exc
        await self._mark_batch_restored(batch_id)
        return restored_result(root, resource_type, "资源已恢复")

    async def _delete_root(
        self,
        *,
        user_id: uuid.UUID,
        resource_type: ResourceDeleteType,
        resource_id: uuid.UUID,
        confirm_preserve_references: bool,
    ) -> list[DeleteResult]:
        root = await self.repository.get_owned(user_id, resource_type, resource_id)
        if root is None:
            raise ResourceNotFound("资源不存在")
        if getattr(root, "deleted_at", None) is not None:
            return [deleted_result(root, resource_type, getattr(root, "deletion_batch_id", None))]
        pending = await self.session.scalar(
            select(DeletionBatch)
            .where(
                DeletionBatch.user_id == user_id,
                DeletionBatch.resource_type == resource_type,
                DeletionBatch.resource_id == resource_id,
                DeletionBatch.status == DeleteStatus.PENDING.value,
            )
            .order_by(DeletionBatch.requested_at.desc())
            .limit(1)
        )
        if pending is not None:
            return await self._repeat_pending_delete(user_id, resource_type, root, pending)
        if resource_type == "ASSET":
            counts = await AssetRepository(self.session).reference_counts([resource_id])
            if counts.get(resource_id, 0) and not confirm_preserve_references:
                raise ConflictError(
                    "资产仍被分镜引用",
                    ErrorCode.ASSET_IN_USE,
                    details={"reference_count": counts[resource_id]},
                )
        jobs = await self.repository.active_jobs(user_id, resource_type, root)
        scope = await self.repository.scope(resource_type, root)
        batch = DeletionBatch(
            user_id=user_id,
            resource_type=resource_type,
            resource_id=resource_id,
            status=DeleteStatus.PENDING.value if jobs else DeleteStatus.DELETED.value,
            result_payload={},
        )
        self.session.add(batch)
        await self.session.flush()
        if jobs:
            await self._request_job_cancellation(jobs, user_id)
            status = DeleteStatus.PENDING
        else:
            await self._apply_soft_delete(scope, user_id, batch.id)
            now = utc_now()
            batch.completed_at = now
            batch.purge_after = now + timedelta(days=self.settings.soft_delete_retention_days)
            status = DeleteStatus.DELETED
        await self._populate_snapshot(
            batch,
            resource_type=resource_type,
            root=root,
            scope=scope,
            user_id=user_id,
        )
        batch.result_payload = pending_payload(
            resource_type,
            resource_id,
            batch.id,
            status,
            scope,
        )
        await self.session.flush()
        return scope_results(resource_id, batch.id, status, scope)

    async def _repeat_pending_delete(
        self,
        user_id: uuid.UUID,
        resource_type: ResourceDeleteType,
        root,
        pending: DeletionBatch,
    ) -> list[DeleteResult]:
        jobs = await self.repository.active_jobs(user_id, resource_type, root)
        scope = await self.repository.scope(resource_type, root)
        if jobs:
            await self._request_job_cancellation(jobs, user_id)
            return scope_results(root.id, pending.id, DeleteStatus.PENDING, scope)
        await self._apply_soft_delete(scope, user_id, pending.id)
        pending.status = DeleteStatus.DELETED.value
        pending.completed_at = utc_now()
        pending.purge_after = utc_now() + timedelta(days=self.settings.soft_delete_retention_days)
        await self._populate_snapshot(
            pending,
            resource_type=resource_type,
            root=root,
            scope=scope,
            user_id=user_id,
        )
        pending.result_payload = pending_payload(
            resource_type,
            root.id,
            pending.id,
            DeleteStatus.DELETED,
            scope,
        )
        await self.session.flush()
        return scope_results(root.id, pending.id, DeleteStatus.DELETED, scope)

    async def _populate_snapshot(
        self,
        batch: DeletionBatch,
        *,
        resource_type: ResourceDeleteType,
        root,
        scope: list,
        user_id: uuid.UUID,
    ) -> None:
        counts: dict[str, int] = {}
        for kind, _item in scope:
            key = kind.lower()
            counts[key] = counts.get(key, 0) + 1
        batch.item_counts = counts
        batch.deleted_by = user_id
        batch.root_name = await self._root_name(resource_type, root)
        project_id = root.id if resource_type == "PROJECT" else getattr(root, "project_id", None)
        batch.project_id = project_id
        if project_id is not None:
            project = await self.session.get(Project, project_id)
            batch.project_name = project.name if project is not None else None
        elif resource_type == "VIDEO_GENERATION_BATCH":
            batch.project_name = None
        batch.thumbnail_media_object_id = await self._thumbnail_media_id(resource_type, root)

    async def _root_name(self, resource_type: ResourceDeleteType, root) -> str:
        if resource_type == "PROJECT":
            return root.name
        if resource_type == "SCRIPT":
            return root.title
        if resource_type == "EPISODE":
            return f"{root.episode_no}. {root.title}"
        if resource_type == "SHOT":
            return root.title or f"镜头 {root.shot_no}"
        if resource_type == "ASSET":
            return root.name
        if resource_type == "VIDEO_GENERATION_BATCH":
            return f"视频批次 {str(root.id)[:8]}"
        if resource_type == "VIDEO_SEGMENT":
            shot = await self.session.get(Shot, root.shot_id)
            return shot.title if shot is not None and shot.title else f"镜头片段 {root.segment_no}"
        episode = await self.session.get(Episode, root.episode_id)
        if episode is not None:
            return f"{episode.episode_no}. {episode.title} 整集视频"
        return "整集视频"

    async def _thumbnail_media_id(
        self,
        resource_type: ResourceDeleteType,
        root,
    ) -> uuid.UUID | None:
        if resource_type == "ASSET":
            return await self.session.scalar(
                select(AssetVersion.media_object_id)
                .where(
                    AssetVersion.asset_id == root.id,
                    AssetVersion.media_object_id.is_not(None),
                )
                .order_by(AssetVersion.version_no.desc())
                .limit(1)
            )
        if resource_type in {"VIDEO_SEGMENT", "EPISODE_VIDEO"}:
            return root.media_object_id
        return None

    async def _request_job_cancellation(self, jobs: list[Job], user_id: uuid.UUID) -> None:
        service = JobService(self.session, self.settings, self.event_bus)
        for job in jobs:
            if job.status == JobStatus.CANCELLING.value:
                continue
            _, event = await service.request_cancel_in_transaction(job.id, user_id)
            if event is not None:
                self._events.append(event)

    async def _apply_soft_delete(
        self,
        scope: list,
        user_id: uuid.UUID,
        batch_id: uuid.UUID,
    ) -> None:
        now = utc_now()
        purge_after = now + timedelta(days=self.settings.soft_delete_retention_days)
        for _kind, item in scope:
            if getattr(item, "deleted_at", None) is not None:
                continue
            if hasattr(item, "deleted_at"):
                item.deleted_at = now
            if hasattr(item, "deleted_by"):
                item.deleted_by = user_id
            if hasattr(item, "deletion_batch_id"):
                item.deletion_batch_id = batch_id
            if hasattr(item, "purge_after"):
                item.purge_after = purge_after
        await self.session.flush()

    async def _restore_scope(
        self,
        resource_type: ResourceDeleteType,
        root,
        batch_id: uuid.UUID | None,
    ) -> list[tuple[str, Any]]:
        if batch_id is None:
            return [(resource_type, root)]
        models = (
            Project,
            Script,
            Episode,
            Shot,
            Asset,
            VideoGenerationBatch,
            VideoSegment,
            EpisodeVideo,
        )
        scope: list[tuple[str, Any]] = []
        for model in models:
            rows = (
                await self.session.scalars(select(model).where(model.deletion_batch_id == batch_id))
            ).all()
            scope.extend(
                (resource_type if item.id == root.id else model.__name__.upper(), item)
                for item in rows
            )
        if not any(item.id == root.id for _kind, item in scope):
            scope.insert(0, (resource_type, root))
        return scope

    async def _validate_restore_parents(
        self,
        resource_type: ResourceDeleteType,
        root,
    ) -> None:
        if resource_type == "SCRIPT":
            project = await self.session.get(Project, root.project_id)
            if project is None or project.deleted_at is not None:
                raise ConflictError("父项目不可用", ErrorCode.RESTORE_CONFLICT)
        elif resource_type == "EPISODE":
            script = await self.session.get(Script, root.script_id)
            if script is None or script.deleted_at is not None:
                raise ConflictError("父剧本不可用", ErrorCode.RESTORE_CONFLICT)
        elif resource_type == "SHOT":
            episode = await self.session.get(Episode, root.episode_id)
            if episode is None or episode.deleted_at is not None:
                raise ConflictError("父剧集不可用", ErrorCode.RESTORE_CONFLICT)
        elif resource_type == "ASSET":
            project = await self.session.get(Project, root.project_id)
            if project is None or project.deleted_at is not None:
                raise ConflictError("父项目不可用", ErrorCode.RESTORE_CONFLICT)
            purged = await self.session.scalar(
                select(MediaObject.id)
                .join(AssetVersion, AssetVersion.media_object_id == MediaObject.id)
                .where(
                    AssetVersion.asset_id == root.id,
                    MediaObject.status == MediaObjectStatus.DELETED.value,
                )
                .limit(1)
            )
            if purged is not None:
                raise ConflictError("资产媒体已被清理", ErrorCode.MEDIA_OBJECT_PURGED)
        elif resource_type in {
            "VIDEO_GENERATION_BATCH",
            "VIDEO_SEGMENT",
            "EPISODE_VIDEO",
        }:
            batch_id = (
                root.id if resource_type == "VIDEO_GENERATION_BATCH" else root.generation_batch_id
            )
            batch = await self.session.get(VideoGenerationBatch, batch_id)
            if batch is None:
                raise ConflictError("父视频批次不可用", ErrorCode.RESTORE_CONFLICT)
            if resource_type != "VIDEO_GENERATION_BATCH" and batch.deleted_at is not None:
                raise ConflictError("父视频批次不可用", ErrorCode.RESTORE_CONFLICT)
            episode = await self.session.get(Episode, batch.episode_id)
            if episode is None or episode.deleted_at is not None:
                raise ConflictError("父剧集不可用", ErrorCode.RESTORE_CONFLICT)

    async def _mark_batch_restored(self, batch_id: uuid.UUID | None) -> None:
        if batch_id is None:
            return
        batch = await self.session.get(DeletionBatch, batch_id)
        if batch is not None:
            batch.status = "RESTORED"
            batch.completed_at = utc_now()
            batch.result_payload = {
                **batch.result_payload,
                "restored_at": utc_now().isoformat(),
            }

    async def _notify(self) -> None:
        service = JobService(self.session, self.settings, self.event_bus)
        for event in self._events:
            await service.events.notify_after_commit(event)
        self._events.clear()

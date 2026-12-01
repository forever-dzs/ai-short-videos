"""删除矩阵涉及的归属、活动任务与级联范围查询。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import JobStatus
from app.db.models.asset import Asset
from app.db.models.deletion import DeletionBatch
from app.db.models.episode import Episode
from app.db.models.job import Job, ProviderTask
from app.db.models.novel import Novel
from app.db.models.project import Project
from app.db.models.script import Script
from app.db.models.shot import Shot
from app.db.models.video import EpisodeVideo, VideoGenerationBatch, VideoSegment
from app.modules.deletions.schemas import ResourceDeleteType

ACTIVE_JOB_STATUSES = [
    JobStatus.PENDING.value,
    JobStatus.QUEUED.value,
    JobStatus.RUNNING.value,
    JobStatus.WAITING_PROVIDER.value,
    JobStatus.WAITING_REVIEW.value,
    JobStatus.CANCELLING.value,
]


class DeletionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_owned(
        self,
        user_id: uuid.UUID,
        resource_type: str,
        resource_id: uuid.UUID,
    ):
        if resource_type == "PROJECT":
            stmt = select(Project).where(Project.id == resource_id, Project.user_id == user_id)
        elif resource_type == "SCRIPT":
            stmt = (
                select(Script)
                .join(Project, Project.id == Script.project_id)
                .where(Script.id == resource_id, Project.user_id == user_id)
            )
        elif resource_type == "EPISODE":
            stmt = (
                select(Episode)
                .join(Project, Project.id == Episode.project_id)
                .where(Episode.id == resource_id, Project.user_id == user_id)
            )
        elif resource_type == "SHOT":
            stmt = (
                select(Shot)
                .join(Project, Project.id == Shot.project_id)
                .where(Shot.id == resource_id, Project.user_id == user_id)
            )
        elif resource_type == "ASSET":
            stmt = select(Asset).where(Asset.id == resource_id, Asset.user_id == user_id)
        elif resource_type == "VIDEO_GENERATION_BATCH":
            stmt = (
                select(VideoGenerationBatch)
                .join(Project, Project.id == VideoGenerationBatch.project_id)
                .where(VideoGenerationBatch.id == resource_id, Project.user_id == user_id)
            )
        elif resource_type == "VIDEO_SEGMENT":
            stmt = (
                select(VideoSegment)
                .join(Project, Project.id == VideoSegment.project_id)
                .where(VideoSegment.id == resource_id, Project.user_id == user_id)
            )
        else:
            stmt = (
                select(EpisodeVideo)
                .join(Project, Project.id == EpisodeVideo.project_id)
                .where(EpisodeVideo.id == resource_id, Project.user_id == user_id)
            )
        return await self.session.scalar(stmt.execution_options(populate_existing=True))

    async def list_deleted_batches(
        self,
        *,
        user_id: uuid.UUID,
        resource_type: str | None,
        project_id: uuid.UUID | None,
        keyword: str | None,
        status: str | None,
        now: datetime,
        offset: int,
        limit: int,
    ) -> tuple[list[DeletionBatch], int]:
        filters = [
            DeletionBatch.user_id == user_id,
            DeletionBatch.status == "DELETED",
        ]
        if resource_type:
            filters.append(DeletionBatch.resource_type == resource_type)
        if project_id:
            filters.append(DeletionBatch.project_id == project_id)
        if keyword:
            pattern = f"%{keyword.strip()}%"
            filters.append(
                or_(
                    DeletionBatch.root_name.ilike(pattern),
                    DeletionBatch.project_name.ilike(pattern),
                )
            )
        expiring_before = now + timedelta(hours=24)
        if status == "EXPIRING":
            filters.extend(
                [
                    DeletionBatch.purge_after.is_not(None),
                    DeletionBatch.purge_after > now,
                    DeletionBatch.purge_after <= expiring_before,
                ]
            )
        elif status == "EXPIRED":
            filters.extend(
                [
                    DeletionBatch.purge_after.is_not(None),
                    DeletionBatch.purge_after <= now,
                ]
            )
        elif status == "RECOVERABLE":
            filters.append(
                or_(
                    DeletionBatch.purge_after.is_(None),
                    DeletionBatch.purge_after > expiring_before,
                )
            )
        rows = list(
            (
                await self.session.scalars(
                    select(DeletionBatch)
                    .where(*filters)
                    .order_by(DeletionBatch.completed_at.desc(), DeletionBatch.requested_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(
            select(func.count()).select_from(DeletionBatch).where(*filters)
        )
        return rows, int(total or 0)

    async def get_deleted_batch(
        self,
        user_id: uuid.UUID,
        batch_id: uuid.UUID,
    ) -> DeletionBatch | None:
        return await self.session.scalar(
            select(DeletionBatch).where(
                DeletionBatch.id == batch_id,
                DeletionBatch.user_id == user_id,
                DeletionBatch.status == "DELETED",
            )
        )

    async def active_jobs(
        self,
        user_id: uuid.UUID,
        resource_type: ResourceDeleteType,
        root,
    ) -> list[Job]:
        project_id = self.project_id(root)
        if project_id is None:
            return []
        jobs = list(
            (
                await self.session.scalars(
                    select(Job).where(
                        Job.user_id == user_id,
                        Job.project_id == project_id,
                        Job.status.in_(ACTIVE_JOB_STATUSES),
                    )
                )
            ).all()
        )
        if resource_type == "PROJECT":
            return jobs
        if resource_type == "SCRIPT":
            episode_ids = set(
                (
                    await self.session.scalars(
                        select(Episode.id).where(Episode.script_id == root.id)
                    )
                ).all()
            )
            return [
                job
                for job in jobs
                if job.input_payload.get("script_id") == str(root.id)
                or self.payload_id_in(job, "episode_id", episode_ids)
            ]
        if resource_type in {"EPISODE", "SHOT", "ASSET", "EPISODE_VIDEO"}:
            key = {
                "EPISODE": "episode_id",
                "SHOT": "shot_id",
                "ASSET": "asset_id",
                "EPISODE_VIDEO": "episode_video_id",
            }[resource_type]
            return [job for job in jobs if job.input_payload.get(key) == str(root.id)]
        if resource_type == "VIDEO_GENERATION_BATCH":
            return [
                job
                for job in jobs
                if job.id == root.job_id or job.input_payload.get("batch_id") == str(root.id)
            ]
        if resource_type == "VIDEO_SEGMENT" and root.provider_task_id:
            provider_job_id = await self.session.scalar(
                select(ProviderTask.job_id).where(ProviderTask.id == root.provider_task_id)
            )
            return [job for job in jobs if job.id == provider_job_id]
        return []

    async def scope(
        self,
        resource_type: ResourceDeleteType,
        root,
    ) -> list[tuple[str, Any]]:
        scope: list[tuple[str, Any]] = [(resource_type, root)]
        if resource_type == "PROJECT":
            await self._project_scope(scope, root.id)
        elif resource_type == "SCRIPT":
            await self._script_scope(scope, root.id)
        elif resource_type == "EPISODE":
            await self._episode_scope(scope, root.id)
        elif resource_type == "VIDEO_GENERATION_BATCH":
            scope.extend(
                await self._model_rows(
                    "VIDEO_SEGMENT",
                    VideoSegment,
                    VideoSegment.generation_batch_id == root.id,
                )
            )
        return scope

    async def _project_scope(self, scope: list, project_id: uuid.UUID) -> None:
        novels = await self.session.scalars(
            select(Novel).where(Novel.project_id == project_id, Novel.deleted_at.is_(None))
        )
        scope.extend(("NOVEL", item) for item in novels.all())
        script_ids = [
            row.id
            for row in (
                await self.session.scalars(
                    select(Script).where(
                        Script.project_id == project_id,
                        Script.deleted_at.is_(None),
                    )
                )
            ).all()
        ]
        await self._script_ids_scope(scope, script_ids)
        scope.extend(
            ("ASSET", item)
            for item in (
                await self.session.scalars(
                    select(Asset).where(
                        Asset.project_id == project_id,
                        Asset.deleted_at.is_(None),
                    )
                )
            ).all()
        )

    async def _script_scope(self, scope: list, script_id: uuid.UUID) -> None:
        episodes = (
            await self.session.scalars(
                select(Episode).where(
                    Episode.script_id == script_id,
                    Episode.deleted_at.is_(None),
                )
            )
        ).all()
        scope.extend(("EPISODE", item) for item in episodes)
        await self._episode_ids_scope(scope, [item.id for item in episodes])

    async def _episode_scope(self, scope: list, episode_id: uuid.UUID) -> None:
        await self._episode_ids_scope(scope, [episode_id])

    async def _episode_ids_scope(self, scope: list, episode_ids: list[uuid.UUID]) -> None:
        if not episode_ids:
            return
        scope.extend(
            ("SHOT", item)
            for item in (
                await self.session.scalars(
                    select(Shot).where(
                        Shot.episode_id.in_(episode_ids),
                        Shot.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        for kind, model, condition in (
            (
                "VIDEO_GENERATION_BATCH",
                VideoGenerationBatch,
                VideoGenerationBatch.episode_id.in_(episode_ids),
            ),
            (
                "VIDEO_SEGMENT",
                VideoSegment,
                VideoSegment.episode_id.in_(episode_ids),
            ),
            (
                "EPISODE_VIDEO",
                EpisodeVideo,
                EpisodeVideo.episode_id.in_(episode_ids),
            ),
        ):
            scope.extend(await self._model_rows(kind, model, condition))

    async def _script_ids_scope(self, scope: list, script_ids: list[uuid.UUID]) -> None:
        if not script_ids:
            return
        scripts = (
            await self.session.scalars(select(Script).where(Script.id.in_(script_ids)))
        ).all()
        scope.extend(("SCRIPT", item) for item in scripts)
        episodes = (
            await self.session.scalars(
                select(Episode).where(
                    Episode.script_id.in_(script_ids),
                    Episode.deleted_at.is_(None),
                )
            )
        ).all()
        scope.extend(("EPISODE", item) for item in episodes)
        await self._episode_ids_scope(scope, [item.id for item in episodes])

    async def _model_rows(self, kind, model, condition) -> list[tuple[str, Any]]:
        rows = (
            await self.session.scalars(select(model).where(condition, model.deleted_at.is_(None)))
        ).all()
        return [(kind, item) for item in rows]

    @staticmethod
    def project_id(root) -> uuid.UUID | None:
        return getattr(root, "project_id", None) or getattr(root, "id", None)

    @staticmethod
    def payload_id_in(job: Job, key: str, ids: set[uuid.UUID]) -> bool:
        value = job.input_payload.get(key)
        try:
            return uuid.UUID(str(value)) in ids
        except (TypeError, ValueError):
            return False

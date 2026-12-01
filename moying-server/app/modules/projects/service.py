"""Project 业务规则、统计、删除和恢复。"""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.common import DeleteResult, RestoreResult
from app.core.config import Settings
from app.core.constants import DeleteStatus, ProjectStatus, RestoreStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import ConflictError, ResourceNotFound
from app.db.models.episode import Episode
from app.db.models.project import Project
from app.db.models.script import Script
from app.modules.jobs.service import JobService
from app.modules.projects.repository import ProjectRepository, SortOption
from app.modules.projects.schemas import (
    CostCurrencyTotal,
    ProjectCreate,
    ProjectOut,
    ProjectOverview,
    ProjectUpdate,
)
from app.realtime.event_bus import RedisEventBus
from app.utils.datetime import ensure_utc, utc_now


class ProjectService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        event_bus: RedisEventBus | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.event_bus = event_bus
        self.repository = ProjectRepository(session)

    async def create(self, user_id: uuid.UUID, payload: ProjectCreate) -> ProjectOut:
        project = await self.create_in_transaction(user_id, payload)
        await self.repository.commit()
        return await self.get_out(project.id, user_id)

    async def create_in_transaction(
        self,
        user_id: uuid.UUID,
        payload: ProjectCreate,
    ) -> Project:
        project = Project(
            user_id=user_id,
            name=payload.name.strip(),
            description=(payload.description or "").strip() or None,
            status=ProjectStatus.ACTIVE.value,
        )
        self.session.add(project)
        await self.session.flush()
        return project

    async def get_out(self, project_id: uuid.UUID, user_id: uuid.UUID) -> ProjectOut:
        project = await self.repository.get(project_id, user_id)
        if project is None:
            raise ResourceNotFound("项目不存在")
        return (await self._assemble([project]))[0]

    async def list(
        self,
        user_id: uuid.UUID,
        *,
        keyword: str | None,
        status: str | None,
        sort: SortOption,
        offset: int,
        limit: int,
    ) -> tuple[list[ProjectOut], int]:
        rows, total = await self.repository.list(
            user_id,
            keyword=keyword,
            status=status,
            sort=sort,
            offset=offset,
            limit=limit,
        )
        return await self._assemble(rows), total

    async def overview(self, project_id: uuid.UUID, user_id: uuid.UUID) -> ProjectOverview:
        project = await self.repository.get(project_id, user_id)
        if project is None:
            raise ResourceNotFound("项目不存在")
        item = (await self._assemble([project]))[0]
        return ProjectOverview(
            project_id=item.id,
            episode_total=item.episode_total,
            episode_completed=item.episode_completed,
            storyboard_episode_completed=item.storyboard_episode_completed,
            shot_total=item.shot_total,
            video_shot_total=item.video_shot_total,
            video_shot_completed=item.video_shot_completed,
            video_segment_total=item.video_segment_total,
            video_segment_completed=item.video_segment_completed,
            episode_video_total=item.episode_video_total,
            asset_total=item.asset_total,
            progress=item.progress,
            cost_by_currency=item.cost_by_currency,
            updated_at=item.updated_at,
        )

    async def update(
        self,
        project_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ProjectUpdate,
    ) -> ProjectOut:
        project = await self.repository.get(project_id, user_id, for_update=True)
        if project is None:
            raise ResourceNotFound("项目不存在")
        values = payload.model_dump(exclude_unset=True)
        if "name" in values:
            project.name = values["name"].strip()
        if "description" in values:
            project.description = (values["description"] or "").strip() or None
        if "status" in values and values["status"] is not None:
            project.status = values["status"].value
        await self.repository.commit()
        return await self.get_out(project_id, user_id)

    async def delete(self, project_id: uuid.UUID, user_id: uuid.UUID) -> DeleteResult:
        project = await self.repository.get(project_id, user_id, for_update=True)
        if project is None:
            raise ResourceNotFound("项目不存在")
        active_jobs = await self.repository.active_jobs(project_id)
        if active_jobs:
            job_service = JobService(self.session, self.settings, self.event_bus)
            for job in active_jobs:
                if job.status != "CANCELLING":
                    await job_service.request_cancel(job.id, user_id)
            return DeleteResult(
                resource_type="PROJECT",
                resource_id=project.id,
                status=DeleteStatus.PENDING,
                pending_reason="WAITING_JOB_CANCELLATION",
                message="等待项目内运行任务安全终止",
            )
        now = utc_now()
        batch_id = uuid.uuid4()
        project.deleted_at = now
        project.deleted_by = user_id
        project.deletion_batch_id = batch_id
        project.purge_after = now + timedelta(days=self.settings.soft_delete_retention_days)
        for novel in await self.repository.project_novels(project_id):
            novel.deleted_at = now
        scripts = list(
            (
                await self.session.scalars(
                    select(Script).where(
                        Script.project_id == project_id,
                        Script.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        for script in scripts:
            script.deleted_at = now
            script.deleted_by = user_id
            script.deletion_batch_id = batch_id
            script.purge_after = project.purge_after
        episodes = list(
            (
                await self.session.scalars(
                    select(Episode).where(
                        Episode.project_id == project_id,
                        Episode.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        for episode in episodes:
            episode.deleted_at = now
            episode.deleted_by = user_id
            episode.deletion_batch_id = batch_id
            episode.purge_after = project.purge_after
        await self.repository.commit()
        return DeleteResult(
            resource_type="PROJECT",
            resource_id=project.id,
            status=DeleteStatus.DELETED,
            message="项目已软删除",
            deletion_batch_id=batch_id,
        )

    async def restore(self, project_id: uuid.UUID, user_id: uuid.UUID) -> RestoreResult:
        project = await self.repository.get(
            project_id,
            user_id,
            include_deleted=True,
            for_update=True,
        )
        if project is None:
            raise ResourceNotFound("项目不存在")
        now = utc_now()
        if project.purge_after and ensure_utc(project.purge_after) <= now:
            raise ConflictError("项目已超过恢复保留期", ErrorCode.RESTORE_CONFLICT)
        batch_id = project.deletion_batch_id
        project.deleted_at = None
        project.deleted_by = None
        project.deletion_batch_id = None
        project.purge_after = None
        scripts = list(
            (
                await self.session.scalars(
                    select(Script).where(
                        Script.project_id == project_id,
                        Script.deletion_batch_id == batch_id,
                    )
                )
            ).all()
        )
        for script in scripts:
            script.deleted_at = None
            script.deleted_by = None
            script.deletion_batch_id = None
            script.purge_after = None
        episodes = list(
            (
                await self.session.scalars(
                    select(Episode).where(
                        Episode.project_id == project_id,
                        Episode.deletion_batch_id == batch_id,
                    )
                )
            ).all()
        )
        for episode in episodes:
            episode.deleted_at = None
            episode.deleted_by = None
            episode.deletion_batch_id = None
            episode.purge_after = None
        for novel in await self.repository.project_novels(project_id):
            novel.deleted_at = None
        await self.repository.commit()
        return RestoreResult(
            resource_type="PROJECT",
            resource_id=project.id,
            status=RestoreStatus.RESTORED,
            restored_at=now,
            message="项目已恢复",
        )

    async def _assemble(self, projects: list[Project]) -> list[ProjectOut]:
        ids = [project.id for project in projects]
        novels = await self.repository.latest_novel_names(ids)
        episodes = await self.repository.episode_counts(ids)
        storyboard_episodes = await self.repository.storyboard_episode_counts(ids)
        shots = await self.repository.shot_counts(ids)
        completed_video_shots = await self.repository.completed_video_shot_counts(ids)
        segments = await self.repository.segment_counts(ids)
        episode_videos = await self.repository.episode_video_counts(ids)
        assets = await self.repository.asset_counts(ids)
        costs = await self.repository.cost_totals(ids)
        output: list[ProjectOut] = []
        for project in projects:
            episode_total, episode_completed = episodes.get(project.id, (0, 0))
            segment_total, segment_completed = segments.get(project.id, (0, 0))
            progress = self._progress(
                episode_total=episode_total,
                storyboard_episode_completed=storyboard_episodes.get(project.id, 0),
                shot_total=shots.get(project.id, 0),
                completed_video_shots=completed_video_shots.get(project.id, 0),
            )
            cost_totals = []
            for currency, values in sorted(costs.get(project.id, {}).items()):
                cost_totals.append(
                    CostCurrencyTotal(
                        currency=currency,
                        amount=values["amount"],
                        estimated_amount=values["estimated"],
                        provider_reported_amount=values["reported"],
                    )
                )
            output.append(
                ProjectOut(
                    id=project.id,
                    name=project.name,
                    description=project.description,
                    status=project.status,
                    novel_name=novels.get(project.id),
                    episode_total=episode_total,
                    episode_completed=episode_completed,
                    storyboard_episode_completed=storyboard_episodes.get(project.id, 0),
                    shot_total=shots.get(project.id, 0),
                    video_shot_total=shots.get(project.id, 0),
                    video_shot_completed=completed_video_shots.get(project.id, 0),
                    video_segment_total=segment_total,
                    video_segment_completed=segment_completed,
                    episode_video_total=episode_videos.get(project.id, 0),
                    asset_total=assets.get(project.id, 0),
                    progress=progress,
                    cost_by_currency=cost_totals,
                    created_at=project.created_at,
                    updated_at=project.updated_at,
                    deleted_at=project.deleted_at,
                )
            )
        return output

    @staticmethod
    def _progress(
        *,
        episode_total: int,
        storyboard_episode_completed: int,
        shot_total: int,
        completed_video_shots: int,
    ) -> float | None:
        if not episode_total:
            return None
        storyboard_progress = storyboard_episode_completed / episode_total
        video_progress = completed_video_shots / shot_total if shot_total else 0.0
        percentage = Decimal(str(storyboard_progress * video_progress * 100))
        return float(percentage.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

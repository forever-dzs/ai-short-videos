"""Episode 查询、保存、版本、删除和恢复。"""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.prompts.registry import PromptRegistry
from app.ai.services.markdown import parse_script_markdown, script_content_hash
from app.ai.services.model_resolver import resolve_llm_config
from app.api.v1.common import DeleteResult, RestoreResult
from app.core.config import Settings
from app.core.constants import DeleteStatus, RestoreStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import ConflictError, ResourceNotFound
from app.db.models.episode import Episode, EpisodeVersion
from app.db.models.job import Job
from app.db.models.project import Project
from app.db.models.script import Script
from app.modules.episodes.repository import EpisodeRepository
from app.modules.episodes.schemas import (
    EpisodeDetailOut,
    EpisodeOut,
    EpisodeVersionOut,
    SaveEpisodeRequest,
    SplitShotsRequest,
)
from app.modules.episodes.versioning import next_episode_version_no
from app.modules.jobs.schemas import JobAccepted
from app.modules.jobs.service import JobService
from app.modules.preferences.service import UserPreferenceService
from app.modules.scripts.downstream import active_downstream_jobs
from app.realtime.event_bus import RedisEventBus
from app.utils.datetime import ensure_utc, utc_now


class EpisodeService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        event_bus: RedisEventBus | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.event_bus = event_bus
        self.repository = EpisodeRepository(session)

    async def list(
        self,
        *,
        user_id: uuid.UUID,
        script_id: uuid.UUID,
        offset: int,
        limit: int,
    ) -> tuple[list[EpisodeOut], int]:
        script = await self.session.scalar(
            select(Script)
            .join(Project, Project.id == Script.project_id)
            .where(
                Script.id == script_id,
                Project.user_id == user_id,
                Script.deleted_at.is_(None),
                Project.deleted_at.is_(None),
            )
        )
        if script is None:
            raise ResourceNotFound("剧本不存在")
        rows, total = await self.repository.list_for_script(
            script_id,
            offset=offset,
            limit=limit,
        )
        return (await self._assemble(rows))[0], total

    async def get_detail(self, episode_id: uuid.UUID, user_id: uuid.UUID) -> EpisodeDetailOut:
        episode = await self.repository.get_owned(episode_id, user_id)
        if episode is None:
            raise ResourceNotFound("剧集不存在")
        return await self._detail(episode)

    async def save(
        self,
        *,
        episode_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: SaveEpisodeRequest,
    ) -> EpisodeDetailOut:
        episode = await self.repository.get_owned(episode_id, user_id, for_update=True)
        if episode is None:
            raise ResourceNotFound("剧集不存在")
        if episode.current_version != payload.base_version:
            raise ConflictError(
                "剧集已在其他位置更新",
                ErrorCode.VERSION_CONFLICT,
                details={"current_version": episode.current_version},
            )
        document = parse_script_markdown(payload.content_markdown)
        content_json = document.model_dump(mode="json")
        content_hash = script_content_hash(payload.content_markdown, content_json)
        version_no = await next_episode_version_no(
            self.session,
            episode_id=episode.id,
            current_version=episode.current_version,
        )
        version = EpisodeVersion(
            episode_id=episode.id,
            version_no=version_no,
            content_markdown=payload.content_markdown,
            content_json=content_json,
            content_hash=content_hash,
            target_duration_sec=payload.target_duration_sec or episode.target_duration_sec,
            source_script_version_id=episode.source_script_version_id,
            created_by=user_id,
        )
        self.session.add(version)
        episode.current_version = version_no
        episode.status = "READY"
        if payload.title:
            episode.title = payload.title.strip()
        if payload.target_duration_sec:
            episode.target_duration_sec = payload.target_duration_sec
        await self.repository.commit()
        return await self.get_detail(episode.id, user_id)

    async def versions(
        self,
        *,
        episode_id: uuid.UUID,
        user_id: uuid.UUID,
        offset: int,
        limit: int,
    ) -> tuple[list[EpisodeVersionOut], int]:
        episode = await self.repository.get_owned(episode_id, user_id)
        if episode is None:
            raise ResourceNotFound("剧集不存在")
        rows, total = await self.repository.versions(
            episode_id,
            offset=offset,
            limit=limit,
        )
        return [self._version_out(row) for row in rows], total

    async def create_split_shots_job_in_transaction(
        self,
        *,
        user_id: uuid.UUID,
        episode_id: uuid.UUID,
        payload: SplitShotsRequest,
    ):
        episode = await self.repository.get_owned(episode_id, user_id, for_update=True)
        if episode is None:
            raise ResourceNotFound("剧集不存在")
        version = await self.session.scalar(
            select(EpisodeVersion).where(
                EpisodeVersion.episode_id == episode.id,
                EpisodeVersion.version_no == payload.episode_version,
            )
        )
        if version is None:
            raise ResourceNotFound("指定剧集版本不存在")
        active_jobs = await active_downstream_jobs(
            self.session,
            user_id=user_id,
            episode_ids=[episode.id],
        )
        if active_jobs:
            raise ConflictError(
                "下游任务正在进行中，请等待完成再进行此操作",
                ErrorCode.JOB_ACTIVE,
                details={"job_ids": [str(job.id) for job in active_jobs]},
                retryable=True,
            )
        model = await resolve_llm_config(
            self.session,
            self.settings,
            user_id=user_id,
            model_config_id=payload.model_config_id,
        )
        preferences = await UserPreferenceService(self.session).get_or_create(user_id)
        prompts = PromptRegistry()
        input_payload = {
            "episode_id": str(episode.id),
            "episode_version_id": str(version.id),
            "episode_version": version.version_no,
            "source_script_version_id": str(version.source_script_version_id)
            if version.source_script_version_id
            else None,
            "episode_hash": version.content_hash,
            "target_duration_sec": payload.target_duration_sec,
            "default_shot_duration_sec": payload.default_shot_duration_sec,
            "duration_strategy": payload.duration_strategy.value,
            "reset_downstream": payload.reset_downstream,
            "model_config_snapshot": model.snapshot,
            "prompt_snapshots": {
                key: prompts.snapshot(key, "1.0.0")
                for key in (
                    "storyboard.plan",
                    "storyboard.writer",
                    "asset.extract",
                    "storyboard.review",
                )
            },
            "review_revision_limit": preferences.storyboard_revision_limit,
            "transient_retry_limit": preferences.transient_retry_limit,
            "retry_backoff_seconds": preferences.retry_backoff_seconds,
        }
        job, event = await JobService(
            self.session,
            self.settings,
            self.event_bus,
        ).create_job_in_transaction(
            user_id=user_id,
            project_id=episode.project_id,
            job_type="STORYBOARD_SPLIT",
            input_payload=input_payload,
        )
        return job, event

    async def delete(self, episode_id: uuid.UUID, user_id: uuid.UUID) -> DeleteResult:
        episode = await self.repository.get_owned(episode_id, user_id, for_update=True)
        if episode is None:
            raise ResourceNotFound("剧集不存在")
        jobs = list(
            (
                await self.session.scalars(
                    select(Job).where(
                        Job.project_id == episode.project_id,
                        Job.status.in_(
                            [
                                "PENDING",
                                "QUEUED",
                                "RUNNING",
                                "WAITING_PROVIDER",
                                "WAITING_REVIEW",
                                "CANCELLING",
                            ]
                        ),
                    )
                )
            ).all()
        )
        related = [job for job in jobs if job.input_payload.get("episode_id") == str(episode.id)]
        if related:
            service = JobService(self.session, self.settings, self.event_bus)
            for job in related:
                if job.status != "CANCELLING":
                    await service.request_cancel(job.id, user_id)
            return DeleteResult(
                resource_type="EPISODE",
                resource_id=episode.id,
                status=DeleteStatus.PENDING,
                pending_reason="WAITING_JOB_CANCELLATION",
                message="等待关联任务安全终止",
            )
        now = utc_now()
        batch_id = uuid.uuid4()
        episode.deleted_at = now
        episode.deleted_by = user_id
        episode.deletion_batch_id = batch_id
        episode.purge_after = now + timedelta(days=self.settings.soft_delete_retention_days)
        await self.repository.commit()
        return DeleteResult(
            resource_type="EPISODE",
            resource_id=episode.id,
            status=DeleteStatus.DELETED,
            message="剧集已软删除",
            deletion_batch_id=batch_id,
        )

    async def restore(self, episode_id: uuid.UUID, user_id: uuid.UUID) -> RestoreResult:
        episode = await self.repository.get_owned(
            episode_id,
            user_id,
            include_deleted=True,
            for_update=True,
        )
        if episode is None:
            raise ResourceNotFound("剧集不存在")
        now = utc_now()
        if episode.purge_after and ensure_utc(episode.purge_after) <= now:
            raise ConflictError("剧集已超过恢复保留期", ErrorCode.RESTORE_CONFLICT)
        script = await self.session.scalar(
            select(Script).where(
                Script.id == episode.script_id,
                Script.deleted_at.is_(None),
            )
        )
        if script is None:
            raise ConflictError("父剧本不可用", ErrorCode.RESTORE_CONFLICT)
        episode.deleted_at = None
        episode.deleted_by = None
        episode.deletion_batch_id = None
        episode.purge_after = None
        await self.repository.commit()
        return RestoreResult(
            resource_type="EPISODE",
            resource_id=episode.id,
            status=RestoreStatus.RESTORED,
            restored_at=now,
            message="剧集已恢复",
        )

    async def _assemble(self, episodes: list[Episode]) -> tuple[list[EpisodeOut], dict]:
        ids = [episode.id for episode in episodes]
        shots = await self.repository.shot_counts(ids)
        completed_video_shots = await self.repository.completed_video_shot_counts(ids)
        segments = await self.repository.segment_counts(ids)
        videos = await self.repository.episode_video_counts(ids)
        versions = await self.repository.current_versions(ids)
        items: list[EpisodeOut] = []
        for episode in episodes:
            total, completed = segments.get(episode.id, (0, 0))
            shot_total = shots.get(episode.id, 0)
            completed_video_shot_count = completed_video_shots.get(episode.id, 0)
            progress = (
                round(completed_video_shot_count * 100 / shot_total, 2)
                if shot_total
                else (100.0 if episode.status == "COMPLETED" else 0.0)
            )
            items.append(
                EpisodeOut(
                    id=episode.id,
                    script_id=episode.script_id,
                    episode_no=episode.episode_no,
                    title=episode.title,
                    target_duration_sec=episode.target_duration_sec,
                    current_version=episode.current_version,
                    status=episode.status,
                    shot_total=shot_total,
                    video_shot_total=shot_total,
                    video_shot_completed=completed_video_shot_count,
                    video_segment_total=total,
                    video_segment_completed=completed,
                    episode_video_total=videos.get(episode.id, 0),
                    progress=progress,
                    created_at=episode.created_at,
                    updated_at=episode.updated_at,
                )
            )
        return items, versions

    async def _detail(self, episode: Episode) -> EpisodeDetailOut:
        items, versions = await self._assemble([episode])
        item = items[0]
        version = versions.get(episode.id)
        return EpisodeDetailOut(
            **item.model_dump(),
            source_script_version_id=episode.source_script_version_id,
            content_markdown=version.content_markdown if version else "",
            content_json=version.content_json if version else {},
            content_hash=version.content_hash if version else "",
        )

    @staticmethod
    def _version_out(version: EpisodeVersion) -> EpisodeVersionOut:
        return EpisodeVersionOut(
            id=version.id,
            episode_id=version.episode_id,
            version=version.version_no,
            content_markdown=version.content_markdown,
            content_json=version.content_json,
            content_hash=version.content_hash,
            target_duration_sec=version.target_duration_sec,
            source_script_version_id=version.source_script_version_id,
            created_at=version.created_at,
        )

    @staticmethod
    def accepted(job: Job) -> JobAccepted:
        return JobAccepted(
            job_id=job.id,
            status=job.status,
            accepted_at=job.created_at,
        )

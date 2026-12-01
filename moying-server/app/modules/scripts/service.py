"""Script 生成 Job、Markdown 保存、版本和拆集。"""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.prompts.registry import PromptRegistry
from app.ai.services.markdown import parse_script_markdown, script_content_hash
from app.ai.services.model_resolver import resolve_llm_config
from app.api.v1.common import DeleteResult, RestoreResult
from app.core.config import Settings
from app.core.constants import DeleteStatus, NovelParseStatus, RestoreStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError, ConflictError, ResourceNotFound
from app.core.permissions import get_owned_project_or_404
from app.db.models.episode import Episode
from app.db.models.job import Job
from app.db.models.novel import Novel
from app.db.models.project import Project
from app.db.models.script import Script, ScriptVersion
from app.db.models.shot import Shot
from app.db.models.user import User
from app.modules.jobs.schemas import JobAccepted
from app.modules.jobs.service import JobService
from app.modules.preferences.service import UserPreferenceService
from app.modules.scripts.downstream import active_downstream_jobs
from app.modules.scripts.repository import ScriptRepository
from app.modules.scripts.schemas import (
    GenerateScriptRequest,
    SaveScriptRequest,
    ScriptOut,
    ScriptVersionOut,
    SplitEpisodesRequest,
)
from app.realtime.event_bus import RedisEventBus
from app.utils.datetime import ensure_utc, utc_now


class ScriptService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        event_bus: RedisEventBus | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.event_bus = event_bus
        self.repository = ScriptRepository(session)

    async def list(
        self,
        *,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
        offset: int,
        limit: int,
    ) -> tuple[list[ScriptOut], int]:
        await get_owned_project_or_404(self.session, user_id, project_id)
        rows, total = await self.repository.list_for_project(
            project_id,
            offset=offset,
            limit=limit,
        )
        return [await self._to_out(row) for row in rows], total

    async def get_out(self, script_id: uuid.UUID, user_id: uuid.UUID) -> ScriptOut:
        script = await self.repository.get_owned(script_id, user_id)
        if script is None:
            raise ResourceNotFound("剧本不存在")
        return await self._to_out(script)

    async def create_generation_in_transaction(
        self,
        *,
        user: User,
        project_id: uuid.UUID,
        payload: GenerateScriptRequest,
    ):
        project = await get_owned_project_or_404(self.session, user.id, project_id)
        novel = await self.session.scalar(
            select(Novel).where(
                Novel.id == payload.novel_id,
                Novel.project_id == project_id,
                Novel.deleted_at.is_(None),
            )
        )
        if novel is None:
            raise ResourceNotFound("项目小说不存在")
        if novel.parse_status != NovelParseStatus.PARSED.value:
            raise AppError(409, ErrorCode.NOVEL_NOT_READY, "小说尚未解析完成")
        model = await resolve_llm_config(
            self.session,
            self.settings,
            user_id=user.id,
            model_config_id=payload.model_config_id,
        )
        preferences = await UserPreferenceService(self.session).get_or_create(user.id)
        episode_count = payload.episode_count or preferences.default_episode_count
        title = f"{project.name} · 剧本"
        placeholder = f"# {title}\n\n剧本正在生成中。"
        content_json = parse_script_markdown(placeholder).model_dump(mode="json")
        script = Script(
            project_id=project_id,
            source_novel_id=novel.id,
            title=title,
            current_version=1,
            episode_count=episode_count,
            content_markdown=placeholder,
            content_json=content_json,
            content_hash=script_content_hash(placeholder, content_json),
            status="GENERATING",
        )
        self.session.add(script)
        await self.session.flush()
        prompts = PromptRegistry()
        input_payload = {
            "script_id": str(script.id),
            "project_id": str(project_id),
            "novel_id": str(novel.id),
            "source_novel_hash": novel.parsed_text_hash,
            "episode_count": episode_count,
            "genre": payload.genre,
            "model_config_snapshot": model.snapshot,
            "writer_prompt_snapshot": prompts.snapshot("script.writer", "1.0.0"),
            "review_prompt_snapshot": prompts.snapshot("script.review", "1.0.0"),
            "review_revision_limit": preferences.script_revision_limit,
            "analysis_depth": preferences.analysis_depth,
            "analysis_max_chunks": preferences.analysis_max_chunks,
            "transient_retry_limit": preferences.transient_retry_limit,
            "retry_backoff_seconds": preferences.retry_backoff_seconds,
        }
        job, event = await JobService(
            self.session,
            self.settings,
            self.event_bus,
        ).create_job_in_transaction(
            user_id=user.id,
            project_id=project_id,
            job_type="GENERATE_SCRIPT",
            input_payload=input_payload,
        )
        return script, job, event

    async def save(
        self,
        *,
        script_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: SaveScriptRequest,
    ) -> ScriptOut:
        script = await self.repository.get_owned(script_id, user_id, for_update=True)
        if script is None:
            raise ResourceNotFound("剧本不存在")
        if script.status == "GENERATING":
            raise ConflictError(
                "剧本仍在生成中，不能编辑",
                ErrorCode.RESOURCE_STATE_CONFLICT,
            )
        if script.current_version != payload.base_version:
            latest = await self.repository.latest_version(script.id)
            raise ConflictError(
                "剧本已在其他位置更新",
                ErrorCode.VERSION_CONFLICT,
                details={
                    "current_version": script.current_version,
                    "latest_version_id": str(latest.id) if latest else None,
                    "current_content_markdown": script.content_markdown,
                },
            )
        document = parse_script_markdown(payload.content_markdown)
        content_json = document.model_dump(mode="json")
        latest = await self.repository.latest_version(script.id)
        version_no = latest.version_no + 1 if latest else 1
        content_hash = script_content_hash(payload.content_markdown, content_json)
        version = ScriptVersion(
            script_id=script.id,
            version_no=version_no,
            content_markdown=payload.content_markdown,
            content_json=content_json,
            content_hash=content_hash,
            source_novel_id=script.source_novel_id,
            source_novel_hash=(
                await self._source_novel_hash(script.source_novel_id)
                if script.source_novel_id
                else None
            ),
            prompt_key="script.user_edit",
            prompt_version="1.0.0",
            created_by=user_id,
        )
        self.session.add(version)
        script.current_version = version_no
        script.content_markdown = payload.content_markdown
        script.content_json = content_json
        script.content_hash = content_hash
        script.status = "READY"
        await self.repository.commit()
        return await self.get_out(script.id, user_id)

    async def versions(
        self,
        *,
        script_id: uuid.UUID,
        user_id: uuid.UUID,
        offset: int,
        limit: int,
    ) -> tuple[list[ScriptVersionOut], int]:
        script = await self.repository.get_owned(script_id, user_id)
        if script is None:
            raise ResourceNotFound("剧本不存在")
        if script.status == "GENERATING":
            raise ConflictError(
                "剧本仍在生成中，不能拆集",
                ErrorCode.RESOURCE_STATE_CONFLICT,
            )
        rows, total = await self.repository.list_versions(
            script_id,
            offset=offset,
            limit=limit,
        )
        return [self._version_out(row) for row in rows], total

    async def create_split_job_in_transaction(
        self,
        *,
        user: User,
        script_id: uuid.UUID,
        payload: SplitEpisodesRequest,
    ):
        script = await self.repository.get_owned(script_id, user.id, for_update=True)
        if script is None:
            raise ResourceNotFound("剧本不存在")
        source_version = await self.repository.version(script.id, payload.source_script_version)
        if source_version is None:
            raise ResourceNotFound("指定剧本版本不存在")
        episodes = await self.repository.episodes(script.id)
        if episodes and len(episodes) != script.episode_count:
            raise ConflictError(
                "重新拆集不能静默改变已有剧集数量",
                ErrorCode.RESOURCE_STATE_CONFLICT,
                details={
                    "existing_episode_count": len(episodes),
                    "requested_episode_count": script.episode_count,
                },
            )
        shot_count = 0
        if episodes:
            shot_count = int(
                await self.session.scalar(
                    select(func.count())
                    .select_from(Shot)
                    .where(
                        Shot.episode_id.in_([episode.id for episode in episodes]),
                        Shot.deleted_at.is_(None),
                    )
                )
                or 0
            )
        active_jobs = await active_downstream_jobs(
            self.session,
            user_id=user.id,
            episode_ids=[episode.id for episode in episodes],
        )
        if active_jobs:
            raise ConflictError(
                "下游任务正在进行中，请等待完成再进行此操作",
                ErrorCode.JOB_ACTIVE,
                details={"job_ids": [str(job.id) for job in active_jobs]},
                retryable=True,
            )
        if shot_count and not payload.reset_downstream:
            raise ConflictError(
                "重新分集需要确认清理已有下游数据",
                ErrorCode.RESOURCE_STATE_CONFLICT,
                details={
                    "requires_downstream_reset": True,
                    "shot_count": shot_count,
                },
            )
        model = await resolve_llm_config(
            self.session,
            self.settings,
            user_id=user.id,
            model_config_id=payload.model_config_id,
        )
        preferences = await UserPreferenceService(self.session).get_or_create(user.id)
        prompt = PromptRegistry().snapshot("episode.split", "1.0.0")
        input_payload = {
            "script_id": str(script.id),
            "source_script_version_id": str(source_version.id),
            "source_script_version": source_version.version_no,
            "source_script_hash": source_version.content_hash,
            "episode_count": script.episode_count,
            "target_duration_sec": preferences.default_episode_duration_sec,
            "reset_downstream": payload.reset_downstream,
            "model_config_snapshot": model.snapshot,
            "prompt_snapshot": prompt,
            "review_revision_limit": preferences.episode_split_revision_limit,
            "transient_retry_limit": preferences.transient_retry_limit,
            "retry_backoff_seconds": preferences.retry_backoff_seconds,
        }
        job, event = await JobService(
            self.session,
            self.settings,
            self.event_bus,
        ).create_job_in_transaction(
            user_id=user.id,
            project_id=script.project_id,
            job_type="SCRIPT_SPLIT_EPISODES",
            input_payload=input_payload,
        )
        return job, event

    async def delete(self, script_id: uuid.UUID, user_id: uuid.UUID) -> DeleteResult:
        script = await self.repository.get_owned(script_id, user_id, for_update=True)
        if script is None:
            raise ResourceNotFound("剧本不存在")
        active_jobs = [
            job
            for job in list(
                (
                    await self.session.scalars(
                        select(Job).where(
                            Job.project_id == script.project_id,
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
            if job.input_payload.get("script_id") == str(script.id)
        ]
        if active_jobs:
            service = JobService(self.session, self.settings, self.event_bus)
            for job in active_jobs:
                if job.status != "CANCELLING":
                    await service.request_cancel(job.id, user_id)
            return DeleteResult(
                resource_type="SCRIPT",
                resource_id=script.id,
                status=DeleteStatus.PENDING,
                pending_reason="WAITING_JOB_CANCELLATION",
                message="等待关联任务安全终止",
            )
        now = utc_now()
        batch_id = uuid.uuid4()
        script.deleted_at = now
        script.deleted_by = user_id
        script.deletion_batch_id = batch_id
        script.purge_after = now + timedelta(days=self.settings.soft_delete_retention_days)
        for episode in await self.repository.episodes(script.id):
            episode.deleted_at = now
            episode.deleted_by = user_id
            episode.deletion_batch_id = batch_id
            episode.purge_after = script.purge_after
        await self.repository.commit()
        return DeleteResult(
            resource_type="SCRIPT",
            resource_id=script.id,
            status=DeleteStatus.DELETED,
            message="剧本已软删除",
            deletion_batch_id=batch_id,
        )

    async def restore(self, script_id: uuid.UUID, user_id: uuid.UUID) -> RestoreResult:
        script = await self.repository.get_owned(
            script_id,
            user_id,
            include_deleted=True,
            for_update=True,
        )
        if script is None:
            raise ResourceNotFound("剧本不存在")
        now = utc_now()
        if script.purge_after and ensure_utc(script.purge_after) <= now:
            raise ConflictError("剧本已超过恢复保留期", ErrorCode.RESTORE_CONFLICT)
        project = await self.session.scalar(
            select(Project).where(Project.id == script.project_id, Project.deleted_at.is_(None))
        )
        if project is None:
            raise ConflictError("父项目不可用", ErrorCode.RESTORE_CONFLICT)
        batch_id = script.deletion_batch_id
        script.deleted_at = None
        script.deleted_by = None
        script.deletion_batch_id = None
        script.purge_after = None
        episodes = list(
            (
                await self.session.scalars(
                    select(Episode).where(
                        Episode.script_id == script.id,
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
        await self.repository.commit()
        return RestoreResult(
            resource_type="SCRIPT",
            resource_id=script.id,
            status=RestoreStatus.RESTORED,
            restored_at=now,
            message="剧本已恢复",
        )

    async def _to_out(self, script: Script) -> ScriptOut:
        version = await self.repository.version(script.id, script.current_version)
        return ScriptOut(
            id=script.id,
            project_id=script.project_id,
            source_novel_id=script.source_novel_id,
            title=script.title,
            version=script.current_version,
            episode_count=script.episode_count,
            content_markdown=script.content_markdown,
            content_json=script.content_json,
            content_hash=script.content_hash,
            status=script.status,
            prompt_key=version.prompt_key if version else None,
            prompt_version=version.prompt_version if version else None,
            created_at=script.created_at,
            updated_at=script.updated_at,
        )

    async def _source_novel_hash(self, novel_id: uuid.UUID) -> str | None:
        novel = await self.session.scalar(
            select(Novel.parsed_text_hash).where(Novel.id == novel_id)
        )
        return novel

    @staticmethod
    def _version_out(version: ScriptVersion) -> ScriptVersionOut:
        return ScriptVersionOut(
            id=version.id,
            script_id=version.script_id,
            version=version.version_no,
            content_markdown=version.content_markdown,
            content_json=version.content_json,
            content_hash=version.content_hash,
            source_novel_id=version.source_novel_id,
            source_novel_hash=version.source_novel_hash,
            prompt_key=version.prompt_key,
            prompt_version=version.prompt_version,
            created_at=version.created_at,
        )

    @staticmethod
    def accepted(job: Job) -> JobAccepted:
        return JobAccepted(
            job_id=job.id,
            status=job.status,
            accepted_at=job.created_at,
        )

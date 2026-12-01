"""SCRIPT_SPLIT_EPISODES Job Handler。"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.ai.schemas.script import EpisodeSplitOutput
from app.ai.services.episode_split import EpisodeSplitPipeline
from app.ai.services.markdown import parse_script_markdown, script_content_hash
from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import ConflictError
from app.db.models.episode import Episode, EpisodeVersion
from app.db.models.job import Job
from app.db.models.script import Script, ScriptVersion
from app.modules.episodes.versioning import next_episode_version_no
from app.modules.replacements.service import ReplacementHistoryService
from app.tasks.handlers.registry import BaseJobHandler, JobCancelled, WorkerJobContext


class EpisodeSplitHandler(BaseJobHandler):
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def execute(self, job: Job, context: WorkerJobContext) -> dict | None:
        script_id = uuid.UUID(str(job.input_payload["script_id"]))
        source_version_id = uuid.UUID(str(job.input_payload["source_script_version_id"]))
        script = await context.session.get(Script, script_id)
        source_version = await context.session.get(ScriptVersion, source_version_id)
        if script is None or source_version is None:
            raise RuntimeError("剧本或指定版本不存在")
        episode_count = int(job.input_payload["episode_count"])
        target_duration = int(job.input_payload["target_duration_sec"])
        existing = list(
            (
                await context.session.scalars(
                    select(Episode)
                    .where(
                        Episode.script_id == script.id,
                        Episode.deleted_at.is_(None),
                    )
                    .order_by(Episode.episode_no.asc())
                )
            ).all()
        )
        if existing and len(existing) != episode_count:
            raise ConflictError(
                "重新拆集不能静默改变已有剧集数量",
                ErrorCode.RESOURCE_STATE_CONFLICT,
            )
        try:
            await context.progress(15, "调用 Episode Splitter")
            await context.check_cancel()
            snapshot = job.input_payload.get("model_config_snapshot", {})
            model_config_id = snapshot.get("model_config_id")
            result = await EpisodeSplitPipeline(
                context.session,
                self.settings,
            ).split(
                job=job,
                script=script,
                source_version=source_version,
                episode_count=episode_count,
                target_duration_sec=target_duration,
                model_config_id=uuid.UUID(model_config_id) if model_config_id else None,
                model_snapshot=snapshot,
            )
            await context.check_cancel()
            cleared = {
                "shots": 0,
                "assets": 0,
                "video_segments": 0,
                "episode_videos": 0,
            }
            if job.input_payload.get("reset_downstream"):
                await context.progress(75, "清理原分集下游数据")
                cleared = await ReplacementHistoryService(
                    context.session,
                    self.settings,
                ).archive_episode_downstream(
                    user_id=job.user_id,
                    episode_ids=[episode.id for episode in existing],
                    source_job_id=job.id,
                    kind="RESET_EPISODES",
                    root_resource_id=script.id,
                )
                await context.check_cancel()
            await context.progress(85, "保存剧集版本")
            await self._persist_episodes(
                context,
                existing=existing,
                output=result.output,
                script=script,
                source_version=source_version,
                user_id=job.user_id,
            )
            return {
                "script_id": str(script.id),
                "source_script_version_id": str(source_version.id),
                "episode_count": episode_count,
                "cleared_downstream": cleared,
            }
        except JobCancelled:
            await context.session.rollback()
            raise
        except Exception:
            await context.session.rollback()
            raise

    @staticmethod
    async def _persist_episodes(
        context: WorkerJobContext,
        *,
        existing: list[Episode],
        output: EpisodeSplitOutput,
        script: Script,
        source_version: ScriptVersion,
        user_id: uuid.UUID,
    ) -> None:
        by_number = {episode.episode_no: episode for episode in existing}
        for plan in output.episodes:
            content_json = parse_script_markdown(plan.content_markdown).model_dump(mode="json")
            content_hash = script_content_hash(plan.content_markdown, content_json)
            episode = by_number.get(plan.episode_no)
            if episode is None:
                episode = Episode(
                    project_id=script.project_id,
                    script_id=script.id,
                    episode_no=plan.episode_no,
                    title=plan.title,
                    status="DRAFT",
                    current_version=1,
                    target_duration_sec=plan.target_duration_sec,
                    source_script_version_id=source_version.id,
                )
                context.session.add(episode)
                await context.session.flush()
                version_no = 1
            else:
                version_no = await next_episode_version_no(
                    context.session,
                    episode_id=episode.id,
                    current_version=episode.current_version,
                )
                episode.title = plan.title
                episode.target_duration_sec = plan.target_duration_sec
                episode.current_version = version_no
                episode.source_script_version_id = source_version.id
                episode.status = "DRAFT"
            context.session.add(
                EpisodeVersion(
                    episode_id=episode.id,
                    version_no=version_no,
                    content_markdown=plan.content_markdown,
                    content_json=content_json,
                    content_hash=content_hash,
                    target_duration_sec=plan.target_duration_sec,
                    source_script_version_id=source_version.id,
                    created_by=user_id,
                )
            )
        await context.session.flush()

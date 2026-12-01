"""GENERATE_SCRIPT Job Handler。"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.ai.prompts.registry import PromptRegistry
from app.ai.services.markdown import script_content_hash
from app.ai.services.script_generation import ScriptGenerationPipeline
from app.core.config import Settings
from app.db.models.job import Job
from app.db.models.novel import Novel
from app.db.models.project import Project
from app.db.models.script import Script, ScriptVersion
from app.modules.prompts.service import PromptTemplateService
from app.tasks.handlers.registry import BaseJobHandler, JobCancelled, WorkerJobContext


class ScriptGenerateHandler(BaseJobHandler):
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def execute(self, job: Job, context: WorkerJobContext) -> dict | None:
        script_id = uuid.UUID(str(job.input_payload["script_id"]))
        novel_id = uuid.UUID(str(job.input_payload["novel_id"]))
        script = await context.session.get(Script, script_id)
        novel = await context.session.get(Novel, novel_id)
        if script is None or novel is None:
            raise RuntimeError("剧本或来源小说不存在")
        project = await context.session.get(Project, script.project_id)
        if project is None:
            raise RuntimeError("项目不存在")
        try:
            await context.progress(10, "读取故事分析")
            await context.check_cancel()
            snapshot = job.input_payload.get("model_config_snapshot", {})
            model_config_id = snapshot.get("model_config_id")
            prompt_overrides = await PromptTemplateService(
                context.session
            ).freeze_for_job(job, ("script.writer",))
            result = await ScriptGenerationPipeline(
                context.session,
                self.settings,
                prompts=PromptRegistry(prompt_overrides),
            ).generate(
                job=job,
                project_name=project.name,
                novel=novel,
                model_config_id=uuid.UUID(model_config_id) if model_config_id else None,
                model_snapshot=snapshot,
                parameters={
                    "episode_count": job.input_payload.get("episode_count"),
                    "genre": job.input_payload.get("genre"),
                },
                on_progress=context.progress,
            )
            await context.check_cancel()
            await context.progress(90, "保存剧本版本")
            latest = await context.session.scalar(
                select(ScriptVersion)
                .where(ScriptVersion.script_id == script.id)
                .order_by(ScriptVersion.version_no.desc())
                .limit(1)
            )
            version_no = (latest.version_no if latest else 0) + 1
            content_json = result.document.model_dump(mode="json")
            content_hash = script_content_hash(result.markdown, content_json)
            version = ScriptVersion(
                script_id=script.id,
                version_no=version_no,
                content_markdown=result.markdown,
                content_json=content_json,
                content_hash=content_hash,
                source_novel_id=novel.id,
                source_novel_hash=result.source_novel_hash,
                prompt_key=result.prompt_snapshot.get("prompt_key"),
                prompt_version=result.prompt_snapshot.get("version"),
                created_by=job.user_id,
            )
            context.session.add(version)
            script.title = result.title
            script.current_version = version_no
            script.content_markdown = result.markdown
            script.content_json = content_json
            script.content_hash = content_hash
            script.status = "READY"
            await context.session.flush()
            return {
                "script_id": str(script.id),
                "version": version_no,
                "review_status": result.review.status.value,
                "review_score": result.review.score,
            }
        except JobCancelled:
            await context.session.rollback()
            await self._mark_failed(context, script_id)
            raise
        except Exception:
            await context.session.rollback()
            await self._mark_failed(context, script_id)
            raise

    @staticmethod
    async def _mark_failed(context: WorkerJobContext, script_id: uuid.UUID) -> None:
        script = await context.session.get(Script, script_id, populate_existing=True)
        if script is not None:
            script.status = "FAILED"
            await context.session.flush()

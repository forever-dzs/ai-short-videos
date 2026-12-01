"""Script Writer 与 Reviewer 的有限修订 Pipeline。"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.prompts.registry import PromptRegistry
from app.ai.schemas.novel import NovelAnalysisOutput
from app.ai.schemas.script import (
    ScriptDocument,
    ScriptGenerationOutput,
    ScriptReviewOutput,
)
from app.ai.services.llm_client import LLMClient
from app.ai.services.markdown import (
    parse_script_markdown,
    validate_script_episode_count,
)
from app.ai.services.novel_analysis import NovelAnalysisPipeline
from app.ai.services.revisions import (
    resolve_revision_limit,
    resolve_transient_retry,
)
from app.core.config import Settings
from app.core.constants import ReviewStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.db.models.job import Job
from app.db.models.novel import Novel, NovelChapter
from app.modules.costs.service import CostService
from app.utils.json import canonical_json


@dataclass(frozen=True)
class ScriptGenerationResult:
    title: str
    markdown: str
    document: ScriptDocument
    review: ScriptReviewOutput
    prompt_snapshot: dict
    model_snapshot: dict
    source_novel_hash: str | None


ProgressCallback = Callable[[float, str], Awaitable[None]]


class ScriptGenerationPipeline:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        *,
        prompts: PromptRegistry | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.llm = LLMClient(session, settings, prompts=prompts)
        self.costs = CostService(session)

    async def generate(
        self,
        *,
        job: Job,
        project_name: str,
        novel: Novel,
        model_config_id: uuid.UUID | None,
        model_snapshot: dict,
        parameters: dict,
        on_progress: ProgressCallback | None = None,
    ) -> ScriptGenerationResult:
        analysis = await self._load_analysis(
            job,
            novel,
            model_config_id,
            model_snapshot,
        )
        feedback = ""
        review: ScriptReviewOutput | None = None
        generation: ScriptGenerationOutput | None = None
        model_snapshot: dict = {}
        writer_snapshot: dict = {}
        revision_limit = resolve_revision_limit(
            job,
            default=self.settings.ai_script_max_review_revisions,
        )
        retry_limit, retry_backoff = resolve_transient_retry(
            job,
            default_limit=1,
            default_backoff_seconds=15,
        )
        for revision in range(revision_limit + 1):
            if on_progress is not None:
                await on_progress(
                    min(20 + revision * 15, 50),
                    f"生成剧本（第 {revision + 1} 轮）",
                )
            writer = await self.llm.generate(
                user_id=job.user_id,
                model_config_id=model_config_id,
                model_snapshot=model_snapshot,
                prompt_key="script.writer",
                prompt_version="1.0.0",
                values={
                    "script_context": canonical_json(
                        {
                            "project_name": project_name,
                            "parameters": parameters,
                            "analysis": analysis.model_dump(mode="json"),
                        }
                    ),
                    "review_feedback": feedback,
                },
                metadata={
                    "project_name": project_name,
                    "parameters": parameters,
                    "analysis": analysis.model_dump(mode="json"),
                    "review_feedback": feedback,
                },
                output_schema=ScriptGenerationOutput,
                task="script_generation",
                retry_limit=retry_limit,
                retry_backoff_seconds=retry_backoff,
            )
            generation = writer.output
            model_snapshot = writer.model.snapshot
            writer_snapshot = self.llm.prompts.snapshot("script.writer", "1.0.0")
            await self.costs.record_llm_call(
                job=job,
                provider=writer.model.provider,
                model_name=writer.model.model_name,
                result=writer.provider_result,
            )
            expected_episodes = int(parameters.get("episode_count") or 0)
            if expected_episodes > 0:
                valid_episode_count, episode_numbers = validate_script_episode_count(
                    generation.markdown,
                    expected_episodes,
                )
                if not valid_episode_count:
                    feedback = (
                        f"上一轮正文实际包含 {len(episode_numbers)} 个剧集标题，"
                        f"编号为 {episode_numbers}，但任务要求恰好 {expected_episodes} 集。"
                        "请完整输出全部剧集，每集必须以 `## 第N集 标题` 开头，"
                        "编号从 1 连续递增，不得只写前几集或合并剧集。"
                    )
                    if revision >= revision_limit:
                        raise AppError(
                            502,
                            ErrorCode.AI_OUTPUT_INVALID,
                            "剧本正文集数与请求不一致",
                            details={
                                "expected": expected_episodes,
                                "actual": len(episode_numbers),
                                "episode_numbers": episode_numbers,
                            },
                        )
                    continue
            if on_progress is not None:
                await on_progress(
                    min(50 + revision * 10, 75),
                    f"审核剧本（第 {revision + 1} 轮）",
                )
            reviewed = await self.llm.generate(
                user_id=job.user_id,
                model_config_id=model_config_id,
                model_snapshot=model_snapshot,
                prompt_key="script.review",
                prompt_version="1.0.0",
                values={
                    "parameters": canonical_json(parameters),
                    "script_markdown": generation.markdown,
                },
                metadata={
                    "parameters": parameters,
                    "script_markdown": generation.markdown,
                },
                output_schema=ScriptReviewOutput,
                task="script_review",
                retry_limit=retry_limit,
                retry_backoff_seconds=retry_backoff,
            )
            review = reviewed.output
            await self.costs.record_llm_call(
                job=job,
                provider=reviewed.model.provider,
                model_name=reviewed.model.model_name,
                result=reviewed.provider_result,
            )
            if review.status is ReviewStatus.APPROVED:
                break
            if review.status is ReviewStatus.REJECTED:
                raise AppError(
                    422,
                    ErrorCode.AI_OUTPUT_INVALID,
                    "剧本审查明确拒绝，停止自动生成",
                    details={"feedback": review.feedback},
                )
            feedback = review.feedback
            if revision >= revision_limit:
                break
        if generation is None or review is None:
            raise AppError(500, ErrorCode.INTERNAL_ERROR, "剧本生成未产生结果")
        try:
            document = parse_script_markdown(generation.markdown)
        except ValidationError as exc:
            raise AppError(
                502,
                ErrorCode.AI_OUTPUT_INVALID,
                "剧本 Markdown 结构化失败",
                details={"errors": exc.errors(include_url=False)},
            ) from exc
        return ScriptGenerationResult(
            title=generation.title,
            markdown=generation.markdown,
            document=document,
            review=review,
            prompt_snapshot=writer_snapshot,
            model_snapshot=model_snapshot,
            source_novel_hash=novel.parsed_text_hash,
        )

    async def _load_analysis(
        self,
        job: Job,
        novel: Novel,
        model_config_id: uuid.UUID | None,
        model_snapshot: dict,
    ) -> NovelAnalysisOutput:
        raw = (novel.parsed_metadata or {}).get("analysis")
        if raw:
            try:
                return NovelAnalysisOutput.model_validate(raw)
            except ValidationError:
                pass
        chapters = list(
            (
                await self.session.scalars(
                    select(NovelChapter)
                    .where(NovelChapter.novel_id == novel.id)
                    .order_by(NovelChapter.seq.asc())
                )
            ).all()
        )
        result = await NovelAnalysisPipeline(self.session, self.settings).analyze(
            job=job,
            novel_title=novel.title,
            chapters=chapters,
            model_config_id=model_config_id,
            model_snapshot=model_snapshot,
        )
        return result.analysis

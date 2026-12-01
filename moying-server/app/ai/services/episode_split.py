"""固定剧本版本的 AI 拆集 Pipeline。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.schemas.script import EpisodeSplitOutput
from app.ai.services.llm_client import LLMClient
from app.ai.services.revisions import resolve_revision_limit, resolve_transient_retry
from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.db.models.job import Job
from app.db.models.script import Script, ScriptVersion
from app.modules.costs.service import CostService
from app.utils.json import canonical_json


@dataclass(frozen=True)
class EpisodeSplitResult:
    output: EpisodeSplitOutput
    prompt_snapshot: dict
    model_snapshot: dict


class EpisodeSplitPipeline:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.llm = LLMClient(session, settings)
        self.costs = CostService(session)

    async def split(
        self,
        *,
        job: Job,
        script: Script,
        source_version: ScriptVersion,
        episode_count: int,
        target_duration_sec: int,
        model_config_id: uuid.UUID | None,
        model_snapshot: dict,
    ) -> EpisodeSplitResult:
        parameters = {
            "script_id": str(script.id),
            "script_version_id": str(source_version.id),
            "script_version": source_version.version_no,
            "episode_count": episode_count,
            "target_duration_sec": target_duration_sec,
        }
        revision_limit = resolve_revision_limit(
            job,
            default=self.settings.ai_script_max_review_revisions,
        )
        retry_limit, retry_backoff = resolve_transient_retry(
            job,
            default_limit=1,
            default_backoff_seconds=15,
        )
        feedback = ""
        for revision in range(revision_limit + 1):
            try:
                generation = await self.llm.generate(
                    user_id=job.user_id,
                    model_config_id=model_config_id,
                    model_snapshot=model_snapshot,
                    prompt_key="episode.split",
                    prompt_version="1.0.0",
                    values={
                        "episode_count": str(episode_count),
                        "review_feedback": feedback,
                        "split_context": canonical_json(parameters),
                        "script_markdown": source_version.content_markdown,
                    },
                    metadata={
                        **parameters,
                        "script_title": script.title,
                        "review_revision": revision,
                    },
                    output_schema=EpisodeSplitOutput,
                    task="episode_split",
                    retry_limit=retry_limit,
                    retry_backoff_seconds=retry_backoff,
                )
            except AppError as exc:
                if exc.error_code != ErrorCode.AI_OUTPUT_INVALID or revision >= revision_limit:
                    raise
                feedback = (
                    "上一轮输出不是符合 EpisodeSplitOutput Schema 的有效 JSON。"
                    "请只输出一个完整 JSON 对象，不要附加 Markdown 或解释。"
                )
                continue
            await self.costs.record_llm_call(
                job=job,
                provider=generation.model.provider,
                model_name=generation.model.model_name,
                result=generation.provider_result,
            )
            output: EpisodeSplitOutput = generation.output
            if len(output.episodes) == episode_count:
                return EpisodeSplitResult(
                    output=output,
                    prompt_snapshot=self.llm.prompts.snapshot("episode.split", "1.0.0"),
                    model_snapshot=generation.model.snapshot,
                )
            if revision >= revision_limit:
                raise AppError(
                    502,
                    ErrorCode.AI_OUTPUT_INVALID,
                    "模型返回的剧集数量与请求不一致",
                    details={"expected": episode_count, "actual": len(output.episodes)},
                )
            feedback = (
                f"上一轮返回了 {len(output.episodes)} 集，但请求要求恰好 {episode_count} 集。"
                "请保持 total 一致并重新输出完整 JSON。"
            )
        raise AppError(
            502,
            ErrorCode.AI_OUTPUT_INVALID,
            "分集在最大修订次数后仍未得到有效结果",
        )

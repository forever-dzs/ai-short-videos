"""Storyboard Planner、Writer、Asset Extractor 与 Reviewer Pipeline。"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.prompts.registry import PromptRegistry
from app.ai.schemas.storyboard import (
    AssetExtractionOutput,
    ContentModerationOutput,
    StoryboardOutput,
    StoryboardPlan,
    StoryboardReviewOutput,
)
from app.ai.services.llm_client import LLMClient
from app.ai.services.revisions import resolve_revision_limit, resolve_transient_retry
from app.core.config import Settings
from app.core.constants import ReviewStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.db.models.job import Job
from app.modules.costs.service import CostService
from app.utils.file_validation import detect_prompt_injection
from app.utils.json import canonical_json


@dataclass(frozen=True)
class StoryboardGenerationResult:
    shots: StoryboardOutput
    assets: AssetExtractionOutput
    review: StoryboardReviewOutput
    prompt_snapshots: dict
    model_snapshot: dict
    safety: dict


class StoryboardGenerationPipeline:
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
        episode_markdown: str,
        model_config_id: uuid.UUID | None,
        model_snapshot: dict,
        target_duration_sec: int,
        default_shot_duration_sec: int,
        duration_strategy: str,
    ) -> StoryboardGenerationResult:
        parameters = {
            "target_duration_sec": target_duration_sec,
            "default_shot_duration_sec": default_shot_duration_sec,
            "duration_strategy": duration_strategy,
            "duration_tolerance_sec": max(5.0, target_duration_sec * 0.2),
            "expected_shot_count": estimated_shot_count(
                target_duration_sec,
                default_shot_duration_sec,
            ),
        }
        retry_limit, retry_backoff = resolve_transient_retry(
            job,
            default_limit=1,
            default_backoff_seconds=15,
        )
        injections = detect_prompt_injection(episode_markdown)
        planner = await self.llm.generate(
            user_id=job.user_id,
            model_config_id=model_config_id,
            model_snapshot=model_snapshot,
            prompt_key="storyboard.plan",
            prompt_version="1.0.0",
            values={
                "parameters": canonical_json(parameters),
                "episode_markdown": episode_markdown,
            },
            metadata=parameters,
            output_schema=StoryboardPlan,
            task="storyboard_plan",
            retry_limit=retry_limit,
            retry_backoff_seconds=retry_backoff,
        )
        plan: StoryboardPlan = planner.output
        await self.costs.record_llm_call(
            job=job,
            provider=planner.model.provider,
            model_name=planner.model.model_name,
            result=planner.provider_result,
        )
        feedback = ""
        writer_result = None
        extraction = None
        review = None
        model_snapshot = planner.model.snapshot
        prompt_snapshots = {
            key: self.llm.prompts.snapshot(key, "1.0.0")
            for key in (
                "storyboard.plan",
                "storyboard.writer",
                "asset.extract",
                "storyboard.review",
            )
        }
        revision_limit = resolve_revision_limit(
            job,
            default=self.settings.ai_script_max_review_revisions,
        )
        for revision in range(revision_limit + 1):
            writer = await self.llm.generate(
                user_id=job.user_id,
                model_config_id=model_config_id,
                model_snapshot=model_snapshot,
                prompt_key="storyboard.writer",
                prompt_version="1.0.0",
                values={
                    "storyboard_context": canonical_json(
                        {
                            "parameters": parameters,
                            "plan": plan.model_dump(mode="json"),
                            "episode_markdown": episode_markdown,
                        }
                    ),
                    "review_feedback": feedback,
                },
                metadata={
                    **parameters,
                    "beats": [beat.model_dump(mode="json") for beat in plan.beats],
                },
                output_schema=StoryboardOutput,
                task="storyboard_writer",
                retry_limit=retry_limit,
                retry_backoff_seconds=retry_backoff,
            )
            writer_result = writer.output
            model_snapshot = writer.model.snapshot
            if len(writer_result.shots) == estimated_shot_count(
                target_duration_sec,
                default_shot_duration_sec,
            ):
                self._normalize_fixed_durations(
                    writer_result,
                    target_duration_sec=target_duration_sec,
                    default_shot_duration_sec=default_shot_duration_sec,
                    duration_strategy=duration_strategy,
                )
            await self.costs.record_llm_call(
                job=job,
                provider=writer.model.provider,
                model_name=writer.model.model_name,
                result=writer.provider_result,
            )
            extraction_call = await self.llm.generate(
                user_id=job.user_id,
                model_config_id=model_config_id,
                model_snapshot=model_snapshot,
                prompt_key="asset.extract",
                prompt_version="1.0.0",
                values={
                    "asset_context": canonical_json(
                        {
                            "project_id": str(job.project_id),
                            "shots": [shot.model_dump(mode="json") for shot in writer_result.shots],
                        }
                    )
                },
                metadata={"shots": [shot.model_dump(mode="json") for shot in writer_result.shots]},
                output_schema=AssetExtractionOutput,
                task="asset_extract",
                retry_limit=retry_limit,
                retry_backoff_seconds=retry_backoff,
            )
            extraction = extraction_call.output
            await self.costs.record_llm_call(
                job=job,
                provider=extraction_call.model.provider,
                model_name=extraction_call.model.model_name,
                result=extraction_call.provider_result,
            )
            moderated = await self.llm.generate(
                user_id=job.user_id,
                model_config_id=model_config_id,
                model_snapshot=model_snapshot,
                prompt_key="review.content_moderation",
                prompt_version="1.0.0",
                values={"content": canonical_json(writer_result.model_dump(mode="json"))},
                metadata={"storyboard": writer_result.model_dump(mode="json")},
                output_schema=ContentModerationOutput,
                task="content_moderation",
                retry_limit=retry_limit,
                retry_backoff_seconds=retry_backoff,
            )
            moderation: ContentModerationOutput = moderated.output
            await self.costs.record_llm_call(
                job=job,
                provider=moderated.model.provider,
                model_name=moderated.model.model_name,
                result=moderated.provider_result,
            )
            if moderation.status is ReviewStatus.REJECTED:
                raise AppError(
                    422,
                    ErrorCode.AI_OUTPUT_INVALID,
                    "分镜内容审核明确拒绝",
                    details={"reason": moderation.reason},
                )
            if moderation.status is ReviewStatus.NEEDS_REVISION:
                feedback = moderation.reason
                if revision >= revision_limit:
                    raise AppError(
                        422,
                        ErrorCode.AI_OUTPUT_INVALID,
                        "分镜内容审核在最大修订次数后仍未通过",
                        details={"feedback": feedback},
                    )
                continue
            try:
                self._validate_durations(
                    writer_result,
                    target_duration_sec=target_duration_sec,
                    default_shot_duration_sec=default_shot_duration_sec,
                    duration_strategy=duration_strategy,
                )
            except AppError as exc:
                if revision >= revision_limit:
                    raise
                actual = exc.details.get("actual")
                if exc.message == "FIXED 策略下镜头数量与时长算法不一致":
                    feedback = (
                        f"镜头数量校验失败：目标 {target_duration_sec} 秒，"
                        f"单镜头 {default_shot_duration_sec} 秒，"
                        f"应输出 {exc.details.get('expected')} 个镜头，"
                        f"实际输出 {actual} 个。请重新规划。"
                    )
                elif exc.message == "AI 自适应镜头超过单镜头参考时长":
                    feedback = (
                        f"镜头时长校验失败：单镜头参考时长为 "
                        f"{default_shot_duration_sec} 秒，"
                        f"镜头 {exc.details.get('shot_nos')} 超过该上限。"
                        "可以缩短镜头，但不得延长到参考时长以上。"
                    )
                else:
                    actual_suffix = f"，实际 {actual} 秒" if actual is not None else ""
                    feedback = (
                        f"分镜时长校验失败：{exc.message}。"
                        f"目标 {target_duration_sec} 秒{actual_suffix}。"
                        "请重新分配镜头数量和 duration_sec，"
                        "确保总时长满足目标容差。"
                    )
                continue
            reviewed = await self.llm.generate(
                user_id=job.user_id,
                model_config_id=model_config_id,
                model_snapshot=model_snapshot,
                prompt_key="storyboard.review",
                prompt_version="1.0.0",
                values={
                    "parameters": canonical_json(parameters),
                    "storyboard_json": canonical_json(writer_result.model_dump(mode="json")),
                },
                metadata={
                    **parameters,
                    "storyboard": writer_result.model_dump(mode="json"),
                },
                output_schema=StoryboardReviewOutput,
                task="storyboard_review",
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
                    "分镜审查明确拒绝",
                    details={"feedback": review.feedback},
                )
            feedback = review.feedback
            if revision >= revision_limit:
                break
        if writer_result is None or extraction is None or review is None:
            raise AppError(500, ErrorCode.INTERNAL_ERROR, "分镜生成未产生结果")
        self._validate_durations(
            writer_result,
            target_duration_sec=target_duration_sec,
            default_shot_duration_sec=default_shot_duration_sec,
            duration_strategy=duration_strategy,
        )
        self._validate_asset_shot_refs(writer_result, extraction)
        return StoryboardGenerationResult(
            shots=writer_result,
            assets=extraction,
            review=review,
            prompt_snapshots=prompt_snapshots,
            model_snapshot=model_snapshot,
            safety={
                "prompt_injection_detected": bool(injections),
                "prompt_injection_indicators": injections,
            },
        )

    @staticmethod
    def _normalize_fixed_durations(
        output: StoryboardOutput,
        *,
        target_duration_sec: int,
        default_shot_duration_sec: int,
        duration_strategy: str,
    ) -> None:
        if duration_strategy != "FIXED" or not output.shots:
            return
        expected_count = estimated_shot_count(
            target_duration_sec,
            default_shot_duration_sec,
        )
        if len(output.shots) != expected_count:
            return
        for shot in output.shots[:-1]:
            shot.duration_sec = float(default_shot_duration_sec)
        final_duration = target_duration_sec - default_shot_duration_sec * (expected_count - 1)
        output.shots[-1].duration_sec = float(
            final_duration if final_duration > 0 else default_shot_duration_sec
        )

    @staticmethod
    def _validate_asset_shot_refs(
        output: StoryboardOutput,
        extraction: AssetExtractionOutput,
    ) -> None:
        shot_numbers = {shot.shot_no for shot in output.shots}
        unknown = sorted(
            {
                shot_no
                for asset in extraction.assets
                for shot_no in asset.shot_nos
                if shot_no not in shot_numbers
            }
        )
        if unknown:
            raise AppError(
                502,
                ErrorCode.AI_OUTPUT_INVALID,
                "资产抽取引用了不存在的镜头编号",
                details={"shot_nos": unknown},
            )

    @staticmethod
    def _validate_durations(
        output: StoryboardOutput,
        *,
        target_duration_sec: int,
        default_shot_duration_sec: int,
        duration_strategy: str,
    ) -> None:
        if duration_strategy == "FIXED":
            expected_count = estimated_shot_count(
                target_duration_sec,
                default_shot_duration_sec,
            )
            if len(output.shots) != expected_count:
                raise AppError(
                    502,
                    ErrorCode.AI_OUTPUT_INVALID,
                    "FIXED 策略下镜头数量与时长算法不一致",
                    details={
                        "expected": expected_count,
                        "actual": len(output.shots),
                    },
                )
            non_final = output.shots[:-1]
            if any(
                abs(shot.duration_sec - default_shot_duration_sec)
                > max(1.0, default_shot_duration_sec * 0.2)
                for shot in non_final
            ):
                raise AppError(
                    502,
                    ErrorCode.AI_OUTPUT_INVALID,
                    "FIXED 策略下非末尾镜头时长偏离参考值",
                )
        else:
            oversized = [
                shot.shot_no
                for shot in output.shots
                if shot.duration_sec > default_shot_duration_sec
            ]
            if oversized:
                raise AppError(
                    502,
                    ErrorCode.AI_OUTPUT_INVALID,
                    "AI 自适应镜头超过单镜头参考时长",
                    details={
                        "shot_nos": oversized,
                        "max_duration_sec": default_shot_duration_sec,
                    },
                )
        total = sum(shot.duration_sec for shot in output.shots)
        tolerance = max(5.0, target_duration_sec * 0.2)
        if abs(total - target_duration_sec) > tolerance:
            raise AppError(
                502,
                ErrorCode.AI_OUTPUT_INVALID,
                "分镜时长总和与目标时长偏差过大",
                details={"expected": target_duration_sec, "actual": total},
            )


def estimated_shot_count(target_duration_sec: int, default_shot_duration_sec: int) -> int:
    return max(1, math.ceil(target_duration_sec / default_shot_duration_sec))

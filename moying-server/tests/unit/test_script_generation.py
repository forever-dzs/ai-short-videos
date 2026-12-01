"""Script generation review-limit behavior."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.ai.schemas.novel import NovelAnalysisOutput, WorldSetting
from app.ai.schemas.script import ScriptGenerationOutput, ScriptReviewOutput
from app.ai.services.llm_client import StructuredGeneration
from app.ai.services.script_generation import ScriptGenerationPipeline
from app.core.config import get_settings
from app.core.constants import ReviewStatus
from app.providers.base import LLMResult, LLMUsage


class FakeLLM:
    def __init__(self, review: ScriptReviewOutput) -> None:
        self.review = review
        self.prompts = SimpleNamespace(snapshot=lambda *_args: {"prompt_key": "test"})

    async def generate(self, **kwargs):
        model = SimpleNamespace(
            provider="mock",
            model_name="mock-script",
            snapshot={"model_config_id": "test"},
        )
        provider_result = LLMResult(
            content={},
            model_name="mock-script",
            usage=LLMUsage(),
        )
        if kwargs["task"] == "script_generation":
            output = ScriptGenerationOutput(
                title="测试剧本",
                logline="A test story.",
                markdown="# 测试剧本\n\n## 第1集 开始\n\nAlice: Hello.",
            )
        else:
            output = self.review
        return StructuredGeneration(
            output=output,
            provider_result=provider_result,
            model=model,
        )


class FakeCosts:
    async def record_llm_call(self, **_kwargs):
        return None


@pytest.mark.asyncio
async def test_generation_keeps_best_draft_after_review_limit(monkeypatch) -> None:
    settings = get_settings().model_copy(update={"ai_script_max_review_revisions": 0})
    pipeline = ScriptGenerationPipeline(session=None, settings=settings)
    analysis = NovelAnalysisOutput(
        summary="A test story.",
        world_setting=WorldSetting(
            setting="A test city.",
            time_period="present day",
        ),
    )
    review = ScriptReviewOutput(
        status=ReviewStatus.NEEDS_REVISION,
        score=80,
        issues=[],
        feedback="Minor continuity fix remains.",
    )
    pipeline.llm = FakeLLM(review)
    pipeline.costs = FakeCosts()

    async def load_analysis(*_args, **_kwargs):
        return analysis

    monkeypatch.setattr(pipeline, "_load_analysis", load_analysis)
    progress: list[tuple[float, str]] = []

    async def on_progress(value: float, stage: str) -> None:
        progress.append((value, stage))

    result = await pipeline.generate(
        job=SimpleNamespace(user_id="user", project_id="project"),
        project_name="Test",
        novel=SimpleNamespace(parsed_text_hash="hash"),
        model_config_id=None,
        model_snapshot={},
        parameters={"episode_count": 1},
        on_progress=on_progress,
    )

    assert result.review.status is ReviewStatus.NEEDS_REVISION
    assert result.markdown.startswith("# 测试剧本")
    assert [value for value, _stage in progress] == [20, 50]

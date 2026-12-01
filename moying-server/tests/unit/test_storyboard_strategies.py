"""分镜时长策略与审核 Schema。"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.ai.schemas.storyboard import (
    AssetExtractionOutput,
    ContentModerationOutput,
    ExtractedAsset,
    PlannedShot,
    StoryboardBeat,
    StoryboardOutput,
    StoryboardPlan,
    StoryboardReviewOutput,
)
from app.ai.services.storyboard_generation import StoryboardGenerationPipeline
from app.core.config import get_settings
from app.core.constants import ReviewStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError


def _shots(durations: list[float]) -> StoryboardOutput:
    return StoryboardOutput(
        shots=[
            PlannedShot(
                shot_no=index + 1,
                title=f"镜头 {index + 1}",
                scene_description="场景描述",
                duration_sec=duration,
            )
            for index, duration in enumerate(durations)
        ]
    )


def test_ai_adaptive_and_fixed_duration_validation() -> None:
    StoryboardGenerationPipeline._validate_durations(
        _shots([15, 15, 15, 15, 15, 15]),
        target_duration_sec=90,
        default_shot_duration_sec=15,
        duration_strategy="AI_ADAPTIVE",
    )
    StoryboardGenerationPipeline._validate_durations(
        _shots([15, 15, 15, 15, 15, 15]),
        target_duration_sec=90,
        default_shot_duration_sec=15,
        duration_strategy="FIXED",
    )
    with pytest.raises(AppError) as error:
        StoryboardGenerationPipeline._validate_durations(
            _shots([5, 5, 5]),
            target_duration_sec=90,
            default_shot_duration_sec=15,
            duration_strategy="FIXED",
        )
    assert error.value.error_code == ErrorCode.AI_OUTPUT_INVALID

    with pytest.raises(AppError) as error:
        StoryboardGenerationPipeline._validate_durations(
            _shots([15, 15, 15]),
            target_duration_sec=60,
            default_shot_duration_sec=15,
            duration_strategy="FIXED",
        )
    assert error.value.details == {"expected": 4, "actual": 3}

    with pytest.raises(AppError) as error:
        StoryboardGenerationPipeline._validate_durations(
            _shots([20, 15, 15, 15, 15, 10]),
            target_duration_sec=90,
            default_shot_duration_sec=15,
            duration_strategy="AI_ADAPTIVE",
        )
    assert error.value.details == {
        "shot_nos": [1],
        "max_duration_sec": 15,
    }


def test_fixed_duration_strategy_normalizes_model_output() -> None:
    shots = _shots([14, 16, 13, 12, 13])

    StoryboardGenerationPipeline._normalize_fixed_durations(
        shots,
        target_duration_sec=68,
        default_shot_duration_sec=15,
        duration_strategy="FIXED",
    )

    assert [shot.duration_sec for shot in shots.shots] == [15, 15, 15, 15, 8]
    StoryboardGenerationPipeline._validate_durations(
        shots,
        target_duration_sec=68,
        default_shot_duration_sec=15,
        duration_strategy="FIXED",
    )


def test_review_status_schema_uses_frozen_enum() -> None:
    with pytest.raises(ValidationError):
        StoryboardOutput(
            shots=[
                PlannedShot(
                    shot_no=1,
                    title="镜头",
                    scene_description="场景",
                    duration_sec=10,
                    review_status="PASSED",
                )
            ]
        )


def test_asset_extraction_must_reference_existing_shots() -> None:
    StoryboardGenerationPipeline._validate_asset_shot_refs(
        _shots([15]),
        AssetExtractionOutput(
            assets=[
                ExtractedAsset(
                    asset_type="PROP",
                    name="旧信",
                    description="残缺的旧信。",
                    prompt="泛黄纸张，焦黑边缘，朱红残印。",
                    relation_type="PROP",
                    shot_nos=[1],
                )
            ]
        ),
    )

    with pytest.raises(AppError) as error:
        StoryboardGenerationPipeline._validate_asset_shot_refs(
            _shots([15]),
            AssetExtractionOutput(
                assets=[
                    ExtractedAsset(
                        asset_type="PROP",
                        name="旧信",
                        description="残缺的旧信。",
                        prompt="泛黄纸张，焦黑边缘，朱红残印。",
                        relation_type="PROP",
                        shot_nos=[2],
                    )
                ]
            ),
        )
    assert error.value.error_code == ErrorCode.AI_OUTPUT_INVALID


@pytest.mark.asyncio
async def test_storyboard_keeps_last_result_when_no_revision_budget_remains() -> None:
    plan = StoryboardPlan(
        beats=[
            StoryboardBeat(
                beat_no=1,
                summary="完整剧情",
                target_duration_sec=60,
            )
        ]
    )
    shots = _shots([15, 15, 15, 15])
    outputs = {
        "storyboard.plan": plan,
        "storyboard.writer": shots,
        "asset.extract": AssetExtractionOutput(assets=[]),
        "review.content_moderation": ContentModerationOutput(
            status=ReviewStatus.APPROVED,
            reason="通过",
        ),
        "storyboard.review": StoryboardReviewOutput(
            status=ReviewStatus.NEEDS_REVISION,
            score=75,
            issues=[],
            feedback="镜头四信息密度过高，建议拆分。",
        ),
    }

    class FakePrompts:
        @staticmethod
        def snapshot(_key, _version):
            return {}

    class FakeLLM:
        prompts = FakePrompts()

        async def generate(self, *, prompt_key, **_kwargs):
            return SimpleNamespace(
                output=outputs[prompt_key],
                model=SimpleNamespace(
                    provider="mock",
                    model_name="mock-storyboard",
                    snapshot={"model_config_id": "mock"},
                ),
                provider_result=SimpleNamespace(),
            )

    class NoopCosts:
        async def record_llm_call(self, **_kwargs):
            return None

    pipeline = StoryboardGenerationPipeline(None, get_settings())
    pipeline.llm = FakeLLM()
    pipeline.costs = NoopCosts()
    result = await pipeline.generate(
        job=SimpleNamespace(
            user_id=uuid.uuid4(),
            project_id=uuid.uuid4(),
            input_payload={
                "review_revision_limit": 0,
                "transient_retry_limit": 0,
            },
        ),
        episode_markdown="剧集正文",
        model_config_id=None,
        model_snapshot={},
        target_duration_sec=60,
        default_shot_duration_sec=15,
        duration_strategy="AI_ADAPTIVE",
    )

    assert result.review.status is ReviewStatus.NEEDS_REVISION
    assert len(result.shots.shots) == 4

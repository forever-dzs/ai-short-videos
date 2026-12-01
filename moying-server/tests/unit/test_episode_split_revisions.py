"""Episode split honors the revision limit frozen in the Job payload."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.ai.schemas.script import EpisodePlan, EpisodeSplitOutput
from app.ai.services.episode_split import EpisodeSplitPipeline
from app.core.config import get_settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError


class FakeLLM:
    def __init__(self) -> None:
        self.calls = 0
        self.prompts = SimpleNamespace(
            snapshot=lambda *_args: {"prompt_key": "episode.split"}
        )

    async def generate(self, **_kwargs):
        self.calls += 1
        if self.calls < 3:
            raise AppError(
                502,
                ErrorCode.AI_OUTPUT_INVALID,
                "invalid provider JSON",
                retryable=True,
            )
        return SimpleNamespace(
            output=EpisodeSplitOutput(
                episodes=[
                    EpisodePlan(
                        episode_no=1,
                        title="第一集",
                        content_markdown="# 第一集",
                        target_duration_sec=90,
                    )
                ]
            ),
            model=SimpleNamespace(
                provider="mock",
                model_name="mock-chat",
                snapshot={"provider": "mock"},
            ),
            provider_result=SimpleNamespace(),
        )


class FakeCosts:
    async def record_llm_call(self, **_kwargs) -> None:
        return None


@pytest.mark.asyncio
async def test_episode_split_retries_until_revision_limit() -> None:
    pipeline = EpisodeSplitPipeline(session=None, settings=get_settings())
    fake_llm = FakeLLM()
    pipeline.llm = fake_llm
    pipeline.costs = FakeCosts()

    result = await pipeline.split(
        job=SimpleNamespace(
            user_id=uuid.uuid4(),
            input_payload={"review_revision_limit": 2},
        ),
        script=SimpleNamespace(id=uuid.uuid4(), title="测试剧本"),
        source_version=SimpleNamespace(
            id=uuid.uuid4(),
            version_no=1,
            content_markdown="# 测试",
        ),
        episode_count=1,
        target_duration_sec=90,
        model_config_id=None,
        model_snapshot={},
    )

    assert fake_llm.calls == 3
    assert len(result.output.episodes) == 1

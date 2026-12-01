"""LLM client retries transient provider failures when configured."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.ai.schemas.script import ScriptReviewOutput
from app.ai.services.llm_client import LLMClient
from app.core.config import get_settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.providers.base import LLMResult, LLMUsage


class FakeAdapter:
    def __init__(self) -> None:
        self.calls = 0

    async def generate_json(self, _request):
        self.calls += 1
        if self.calls == 1:
            raise AppError(
                429,
                ErrorCode.PROVIDER_RATE_LIMITED,
                "rate limited",
                retryable=True,
            )
        return LLMResult(
            content={
                "status": "APPROVED",
                "score": 90,
                "issues": [],
                "feedback": "通过",
            },
            model_name="mock-chat",
            usage=LLMUsage(),
        )


class InvalidJsonThenSuccessAdapter(FakeAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.prompts: list[str] = []

    async def generate_json(self, request):
        self.calls += 1
        self.prompts.append(request.user_prompt)
        if self.calls == 1:
            raise AppError(
                502,
                ErrorCode.AI_OUTPUT_INVALID,
                "模型输出不是有效 JSON",
                retryable=True,
            )
        return LLMResult(
            content={
                "status": "APPROVED",
                "score": 90,
                "issues": [],
                "feedback": "通过",
            },
            model_name="mock-chat",
            usage=LLMUsage(),
        )


@pytest.mark.asyncio
async def test_llm_retries_retryable_provider_error(monkeypatch) -> None:
    adapter = FakeAdapter()
    model = SimpleNamespace(
        provider="mock",
        model_name="mock-chat",
        api_key="test",
        base_url=None,
        adapter=adapter,
    )

    async def resolve_model(*_args, **_kwargs):
        return model

    monkeypatch.setattr(
        "app.ai.services.llm_client.resolve_llm_config",
        resolve_model,
    )
    client = LLMClient(session=None, settings=get_settings())

    result = await client.generate(
        user_id=uuid.uuid4(),
        model_config_id=None,
        model_snapshot={},
        prompt_key="script.review",
        prompt_version="1.0.0",
        values={"parameters": "{}", "script_markdown": "# 测试"},
        metadata={},
        output_schema=ScriptReviewOutput,
        task="script_review",
        retry_limit=1,
        retry_backoff_seconds=0,
    )

    assert adapter.calls == 2
    assert result.output.score == 90


@pytest.mark.asyncio
async def test_llm_retries_invalid_json_with_correction_prompt(monkeypatch) -> None:
    adapter = InvalidJsonThenSuccessAdapter()
    model = SimpleNamespace(
        provider="mock",
        model_name="mock-chat",
        api_key="test",
        base_url=None,
        adapter=adapter,
    )

    async def resolve_model(*_args, **_kwargs):
        return model

    monkeypatch.setattr(
        "app.ai.services.llm_client.resolve_llm_config",
        resolve_model,
    )
    client = LLMClient(session=None, settings=get_settings())

    result = await client.generate(
        user_id=uuid.uuid4(),
        model_config_id=None,
        model_snapshot={},
        prompt_key="script.review",
        prompt_version="1.0.0",
        values={"parameters": "{}", "script_markdown": "# 测试"},
        metadata={},
        output_schema=ScriptReviewOutput,
        task="script_review",
        retry_limit=1,
        retry_backoff_seconds=0,
    )

    assert result.output.score == 90
    assert adapter.calls == 2
    assert "previous response was not valid JSON" not in adapter.prompts[0]
    assert "previous response was not valid JSON" in adapter.prompts[1]

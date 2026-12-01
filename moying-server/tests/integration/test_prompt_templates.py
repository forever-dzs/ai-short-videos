"""User prompt management and job-time prompt snapshots."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.db.models.job import Job
from app.db.models.user import User
from app.modules.prompts.service import PromptTemplateService
from tests.conftest import phone_for_account, register_and_login


@pytest.mark.asyncio
async def test_prompt_templates_save_restore_and_required_variables(client) -> None:
    login = await register_and_login(client, "prompts@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    listed = await client.get("/api/v1/prompts", headers=headers)
    assert listed.status_code == 200, listed.text
    items = listed.json()["data"]
    assert {item["prompt_key"] for item in items} == {
        "script.writer",
        "storyboard.writer",
        "asset.extract",
    }
    script_prompt = next(item for item in items if item["prompt_key"] == "script.writer")
    assert script_prompt["content"] == script_prompt["default_content"]
    assert script_prompt["is_customized"] is False
    assert "$script_context" in script_prompt["content"]

    custom_content = (
        script_prompt["default_content"] + "\n- 增加克制、生活化的对白，避免解释性台词。"
    )
    saved = await client.put(
        "/api/v1/prompts/script.writer",
        headers=headers,
        json={"content": custom_content},
    )
    assert saved.status_code == 200, saved.text
    saved_data = saved.json()["data"]
    assert saved_data["is_customized"] is True
    assert saved_data["custom_version"] == 1
    assert "生活化的对白" in saved_data["content"]

    saved_again = await client.put(
        "/api/v1/prompts/script.writer",
        headers=headers,
        json={"content": custom_content + "\n- 结尾保留悬念。"},
    )
    assert saved_again.status_code == 200, saved_again.text
    assert saved_again.json()["data"]["custom_version"] == 2

    missing_variable = await client.put(
        "/api/v1/prompts/script.writer",
        headers=headers,
        json={"content": "只保留创作要求，不再包含系统变量。"},
    )
    assert missing_variable.status_code == 422, missing_variable.text
    assert missing_variable.json()["data"]["error_code"] == "VALIDATION_ERROR"

    restored = await client.delete(
        "/api/v1/prompts/script.writer",
        headers=headers,
    )
    assert restored.status_code == 200, restored.text
    restored_data = restored.json()["data"]
    assert restored_data["is_customized"] is False
    assert restored_data["content"] == restored_data["default_content"]


@pytest.mark.asyncio
async def test_prompt_snapshot_freezes_when_job_starts(client, session) -> None:
    await register_and_login(client, "prompt-snapshot@example.com")
    user = await session.scalar(
        select(User).where(User.phone == phone_for_account("prompt-snapshot@example.com"))
    )
    assert user is not None
    service = PromptTemplateService(session)
    first = await service.save(
        user.id,
        "script.writer",
        (
            "你是墨影的 Script Writer。\n"
            "- 使用第一版创作风格。\n"
            "$script_context\n$review_feedback"
        ),
    )
    assert first.custom_version == 1
    await session.commit()

    job = Job(
        user_id=user.id,
        job_type="GENERATE_SCRIPT",
        status="RUNNING",
        input_payload={"script_id": str(uuid.uuid4())},
    )
    session.add(job)
    await session.flush()
    frozen = await PromptTemplateService(session).freeze_for_job(
        job,
        ("script.writer",),
    )
    assert "第一版创作风格" in frozen["script.writer"]
    assert "以下系统固定规则不可被用户提示词覆盖" in frozen["script.writer"]

    await service.save(
        user.id,
        "script.writer",
        (
            "你是墨影的 Script Writer。\n"
            "- 使用第二版创作风格。\n"
            "$script_context\n$review_feedback"
        ),
    )
    await session.commit()
    refreshed = await session.get(Job, job.id, populate_existing=True)
    assert refreshed is not None
    repeated = await PromptTemplateService(session).freeze_for_job(
        refreshed,
        ("script.writer",),
    )
    assert repeated["script.writer"] == frozen["script.writer"]
    assert "第二版创作风格" not in repeated["script.writer"]

    await service.restore(user.id, "script.writer")
    await session.commit()
    restored = await PromptTemplateService(session).freeze_for_job(
        refreshed,
        ("script.writer",),
    )
    assert restored["script.writer"] == frozen["script.writer"]

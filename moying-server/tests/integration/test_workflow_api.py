"""小说解析、剧本生成、Markdown 保存和拆集全链路。"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models.asset import Asset, AssetVersion
from app.db.models.cost import CostRecord
from app.db.models.job import Job
from app.db.models.media import MediaObject
from app.db.models.novel import Novel
from app.db.models.user import User
from app.modules.jobs.service import JobService
from app.tasks.handlers.episode_split import EpisodeSplitHandler
from app.tasks.handlers.novel_parse import NovelParseHandler
from app.tasks.handlers.registry import HandlerRegistry, WorkerJobContext
from app.tasks.handlers.script_generate import ScriptGenerateHandler
from app.tasks.handlers.storyboard_split import StoryboardSplitHandler
from tests.conftest import (
    create_ready_model_config,
    phone_for_account,
    register_and_login,
)
from tests.integration.test_project_api import _create_project


async def _run_job(session, registry: HandlerRegistry, job_id: uuid.UUID) -> None:
    service = JobService(session, get_settings())
    job = await service.claim_job(job_id, "test-worker")
    assert job is not None
    handler = registry.get(job.job_type)
    assert handler is not None
    context = WorkerJobContext(
        job_id=job.id,
        worker_id="test-worker",
        session=session,
        service=service,
    )
    output = await handler.execute(job, context)
    await service.complete(job.id, "test-worker", output_payload=output)


@pytest.mark.asyncio
async def test_stage2_production_workflow(client, session, storage) -> None:
    login = await register_and_login(client, "workflow@example.com")
    token = login["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = await _create_project(client, token, "雪落长安")
    await create_ready_model_config(
        client,
        headers,
        api_key="workflow-key",
    )

    content = (
        "第一章 雪落\n长安城下起大雪，沈砚遇见故人。\n\n"
        "第二章 城南\n两人追查旧案，关系出现转折。\n\n"
        "第三章 归人\n真相揭开，主角做出最终选择。"
    ).encode()
    checksum = hashlib.sha256(content).hexdigest()
    init = await client.post(
        f"/api/v1/projects/{project['id']}/novels/upload",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "filename": "雪落长安.txt",
            "content_type": "text/plain",
            "size_bytes": len(content),
            "sha256": checksum,
        },
    )
    ticket = init.json()["data"]
    storage.put(storage.last_key, content, "text/plain")
    completed = await client.post(
        f"/api/v1/novels/{ticket['novel_id']}/complete-upload",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "size_bytes": len(content),
            "content_type": "text/plain",
            "checksum": checksum,
        },
    )
    assert completed.status_code == 200, completed.text
    parse_job_response = await client.post(
        f"/api/v1/novels/{ticket['novel_id']}/parse",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={"episode_count": 3},
    )
    assert parse_job_response.status_code == 202, parse_job_response.text
    registry = HandlerRegistry()
    registry.register("PARSE_NOVEL", NovelParseHandler(get_settings(), storage))
    await _run_job(
        session,
        registry,
        uuid.UUID(parse_job_response.json()["data"]["job_id"]),
    )
    parsed_novel = await session.get(Novel, uuid.UUID(ticket["novel_id"]))
    assert parsed_novel is not None
    assert parsed_novel.parse_status == "PARSED"
    assert parsed_novel.parsed_metadata["analysis"]["summary"]

    generated = await client.post(
        f"/api/v1/projects/{project['id']}/scripts/generate",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "novel_id": ticket["novel_id"],
            "episode_count": 3,
            "genre": "古风悬疑",
        },
    )
    assert generated.status_code == 202, generated.text
    script_job = await session.get(Job, uuid.UUID(generated.json()["data"]["job_id"]))
    assert script_job is not None
    assert script_job.input_payload["review_revision_limit"] == 2
    registry.register("GENERATE_SCRIPT", ScriptGenerateHandler(get_settings()))
    await _run_job(
        session,
        registry,
        uuid.UUID(generated.json()["data"]["job_id"]),
    )
    scripts = await client.get(
        f"/api/v1/projects/{project['id']}/scripts",
        headers=headers,
    )
    script_data = scripts.json()["data"]["items"][0]
    script_id = script_data["id"]
    assert script_data["status"] == "READY"
    assert script_data["version"] == 1

    saved = await client.put(
        f"/api/v1/scripts/{script_id}",
        headers=headers,
        json={
            "base_version": 1,
            "content_markdown": script_data["content_markdown"] + "\n\n## 用户修订\n\n新增场景。",
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["data"]["version"] == 2
    conflict = await client.put(
        f"/api/v1/scripts/{script_id}",
        headers=headers,
        json={
            "base_version": 1,
            "content_markdown": "# stale",
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["data"]["error_code"] == "VERSION_CONFLICT"
    versions = await client.get(
        f"/api/v1/scripts/{script_id}/versions",
        headers=headers,
    )
    assert versions.json()["data"]["total"] == 2

    split = await client.post(
        f"/api/v1/scripts/{script_id}/split-episodes",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "source_script_version": 2,
        },
    )
    assert split.status_code == 202, split.text
    split_job_id = split.json()["data"]["job_id"]
    split_job = await session.get(Job, uuid.UUID(split_job_id))
    assert split_job is not None
    assert split_job.input_payload["review_revision_limit"] == 2
    active_split = await client.get(
        f"/api/v1/jobs/active?script_id={script_id}",
        headers=headers,
    )
    assert active_split.status_code == 200, active_split.text
    assert split_job_id in {item["id"] for item in active_split.json()["data"]}
    registry.register("SCRIPT_SPLIT_EPISODES", EpisodeSplitHandler(get_settings()))
    await _run_job(
        session,
        registry,
        uuid.UUID(split_job_id),
    )
    episodes = await client.get(
        f"/api/v1/scripts/{script_id}/episodes",
        headers=headers,
    )
    assert episodes.json()["data"]["total"] == 3
    first_episode = episodes.json()["data"]["items"][0]
    detail = await client.get(
        f"/api/v1/episodes/{first_episode['id']}",
        headers=headers,
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["source_script_version_id"]

    edit = await client.put(
        f"/api/v1/episodes/{first_episode['id']}",
        headers=headers,
        json={
            "base_version": 1,
            "content_markdown": "## 用户编辑\n\n用户已经修改本集。",
            "title": "用户定稿",
            "target_duration_sec": 80,
        },
    )
    assert edit.status_code == 200, edit.text
    edited_episode = edit.json()["data"]
    split_shots = await client.post(
        f"/api/v1/episodes/{first_episode['id']}/split-shots",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "episode_version": edited_episode["current_version"],
            "target_duration_sec": 90,
            "default_shot_duration_sec": 15,
            "duration_strategy": "AI_ADAPTIVE",
        },
    )
    assert split_shots.status_code == 202, split_shots.text
    split_shots_job_id = split_shots.json()["data"]["job_id"]
    active_before = await client.get(
        f"/api/v1/jobs/active?episode_id={first_episode['id']}",
        headers=headers,
    )
    assert active_before.status_code == 200, active_before.text
    assert split_shots_job_id in {item["id"] for item in active_before.json()["data"]}
    active_for_script = await client.get(
        f"/api/v1/jobs/active?script_id={script_id}",
        headers=headers,
    )
    assert split_shots_job_id in {item["id"] for item in active_for_script.json()["data"]}
    storyboard_job = await session.get(Job, uuid.UUID(split_shots.json()["data"]["job_id"]))
    assert storyboard_job is not None
    assert storyboard_job.input_payload["review_revision_limit"] == 2
    registry.register("STORYBOARD_SPLIT", StoryboardSplitHandler(get_settings()))
    await _run_job(
        session,
        registry,
        uuid.UUID(split_shots.json()["data"]["job_id"]),
    )
    active_after = await client.get(
        f"/api/v1/jobs/active?episode_id={first_episode['id']}",
        headers=headers,
    )
    assert active_after.status_code == 200
    assert split_shots_job_id not in {item["id"] for item in active_after.json()["data"]}
    shots = await client.get(
        f"/api/v1/episodes/{first_episode['id']}/shots",
        headers=headers,
    )
    assert shots.status_code == 200, shots.text
    assert shots.json()["data"]["total"] >= 1
    shot = shots.json()["data"]["items"][0]
    assert shot["review_status"] == "APPROVED"
    assert shot["assets"]
    assert all(item["relation_source"] == "SHOT" for item in shot["assets"])

    shot_detail = await client.get(f"/api/v1/shots/{shot['id']}", headers=headers)
    assert shot_detail.status_code == 200
    assert shot_detail.json()["data"]["version"]["source_episode_version_id"]
    assert len(shot_detail.json()["data"]["review_history"]) == 1
    updated_shot = await client.put(
        f"/api/v1/shots/{shot['id']}",
        headers=headers,
        json={
            "base_version": 1,
            "scene_description": "用户修改后的场景描述",
            "dialogue": "新的台词",
            "camera_movement": "快速推进",
            "image_prompt": "用户修改后的图片 Prompt",
            "video_prompt": "用户修改后的视频 Prompt",
            "duration_sec": 15,
            "shot_size": "CLOSE_UP",
        },
    )
    assert updated_shot.status_code == 200, updated_shot.text
    assert updated_shot.json()["data"]["version"]["review_status"] == "PENDING"
    stale_shot = await client.put(
        f"/api/v1/shots/{shot['id']}",
        headers=headers,
        json={
            "base_version": 1,
            "scene_description": "过期覆盖",
            "duration_sec": 10,
        },
    )
    assert stale_shot.status_code == 409
    prompted = await client.put(
        f"/api/v1/shots/{shot['id']}/prompt",
        headers=headers,
        json={
            "base_version": 2,
            "image_prompt": "新的图片提示词",
            "video_prompt": "新的视频提示词",
        },
    )
    assert prompted.status_code == 200
    prompted_data = prompted.json()["data"]
    assert prompted_data["version"]["video_prompt_override"]
    assert prompted_data["shot"]["assets"]
    assert (
        prompted_data["video_prompt_preview"] == prompted_data["version"]["video_prompt_override"]
    )
    restored_default = await client.put(
        f"/api/v1/shots/{shot['id']}/prompt",
        headers=headers,
        json={
            "base_version": 3,
            "image_prompt": "新的图片提示词",
            "video_prompt": "",
            "use_default": True,
        },
    )
    assert restored_default.status_code == 200
    assert restored_default.json()["data"]["version"]["video_prompt_override"] is None
    assert restored_default.json()["data"]["shot"]["assets"]
    history = await client.get(f"/api/v1/shots/{shot['id']}", headers=headers)
    assert len(history.json()["data"]["review_history"]) == 4

    assets = await client.get("/api/v1/assets", headers=headers)
    assert assets.status_code == 200
    assert assets.json()["data"]["total"] >= 2
    quote_asset_response = await client.post(
        "/api/v1/assets",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "project_id": project["id"],
            "source_script_id": script_id,
            "asset_type": "PROP",
            "name": "新引用道具",
            "description": "用于验证从资产库引用到分镜",
            "prompt": "道具设定图",
            "metadata": {},
        },
    )
    assert quote_asset_response.status_code == 201, quote_asset_response.text
    quote_asset_id = uuid.UUID(quote_asset_response.json()["data"]["id"])
    quote_asset = await session.get(Asset, quote_asset_id)
    assert quote_asset is not None
    quote_media = MediaObject(
        user_id=quote_asset.user_id,
        project_id=quote_asset.project_id,
        bucket="test-bucket",
        storage_key=f"{quote_asset.user_id}/image/quote-asset.png",
        original_filename="quote-asset.png",
        mime_type="image/png",
        size_bytes=4,
        media_type="IMAGE",
        status="READY",
        aigc_label_required=True,
        label_status="APPLIED",
        label_applied_at=datetime.now(UTC),
        label_policy_version="test-label-v1",
        label_payload={},
    )
    session.add(quote_media)
    await session.flush()
    quote_asset.current_version = 2
    quote_version = AssetVersion(
        asset_id=quote_asset.id,
        version_no=2,
        prompt="已生成道具图",
        media_object_id=quote_media.id,
        metadata_={"width": 1024, "height": 1024},
    )
    session.add(quote_version)
    await session.commit()

    bound = await client.post(
        f"/api/v1/shots/{shot['id']}/assets",
        headers=headers,
        json={"base_version": 4, "asset_ids": [str(quote_asset.id)]},
    )
    assert bound.status_code == 200, bound.text
    bound_data = bound.json()["data"]
    assert bound_data["version"]["version"] == 5
    bound_asset = next(
        item for item in bound_data["shot"]["assets"] if item["asset_id"] == str(quote_asset.id)
    )
    assert bound_asset["prompt_reference_enabled"] is True
    assert bound_asset["relation_source"] == "REFERENCE"
    assert bound_asset["thumbnail_url"].startswith("memory://")
    duplicate_bind = await client.post(
        f"/api/v1/shots/{shot['id']}/assets",
        headers=headers,
        json={"base_version": 5, "asset_ids": [str(quote_asset.id)]},
    )
    assert duplicate_bind.status_code == 409

    disabled_reference = await client.put(
        f"/api/v1/shots/{shot['id']}/prompt",
        headers=headers,
        json={
            "base_version": 5,
            "video_prompt": "",
            "use_default": True,
            "reference_asset_version_ids": [],
        },
    )
    assert disabled_reference.status_code == 200, disabled_reference.text
    disabled_asset = next(
        item
        for item in disabled_reference.json()["data"]["shot"]["assets"]
        if item["asset_id"] == str(quote_asset.id)
    )
    assert disabled_asset["prompt_reference_enabled"] is False
    assert "新引用道具" not in disabled_reference.json()["data"]["video_prompt_preview"]

    enabled_reference = await client.put(
        f"/api/v1/shots/{shot['id']}/prompt",
        headers=headers,
        json={
            "base_version": 6,
            "video_prompt": "",
            "use_default": True,
            "reference_asset_version_ids": [str(quote_version.id)],
        },
    )
    assert enabled_reference.status_code == 200, enabled_reference.text
    enabled_asset = next(
        item
        for item in enabled_reference.json()["data"]["shot"]["assets"]
        if item["asset_id"] == str(quote_asset.id)
    )
    assert enabled_asset["prompt_reference_enabled"] is True
    assert enabled_asset["relation_source"] == "REFERENCE"
    assert enabled_asset["reference_status"] == "ACTIVE"
    assert "新引用道具" in enabled_reference.json()["data"]["video_prompt_preview"]

    asset = assets.json()["data"]["items"][0]
    asset_row = await session.get(Asset, uuid.UUID(asset["id"]))
    assert asset_row is not None
    asset_row.current_version += 1
    session.add(
        AssetVersion(
            asset_id=asset_row.id,
            version_no=asset_row.current_version,
            prompt="最终绘图提示词，包含服务端版式",
            metadata_={"base_prompt": "更新后的资产视觉设定"},
        )
    )
    await session.commit()
    references = await client.get(
        f"/api/v1/assets/{asset['id']}/references",
        headers=headers,
    )
    assert references.status_code == 200
    assert references.json()["data"]
    referenced_shot = await client.get(
        f"/api/v1/shots/{references.json()['data'][0]['shot_id']}",
        headers=headers,
    )
    referenced_asset = next(
        item
        for item in referenced_shot.json()["data"]["shot"]["assets"]
        if item["asset_id"] == asset["id"]
    )
    assert referenced_asset["asset_prompt"] == "更新后的资产视觉设定"
    protected_asset = await client.delete(
        f"/api/v1/assets/{asset['id']}",
        headers=headers,
    )
    assert protected_asset.status_code == 409
    assert protected_asset.json()["data"]["error_code"] == "ASSET_IN_USE"
    deleted_asset = await client.delete(
        f"/api/v1/assets/{asset['id']}?confirm_preserve_references=true",
        headers=headers,
    )
    assert deleted_asset.status_code == 200
    deleted_reference = await client.get(
        f"/api/v1/shots/{references.json()['data'][0]['shot_id']}",
        headers=headers,
    )
    assert deleted_reference.status_code == 200
    deleted_reference_asset = next(
        item
        for item in deleted_reference.json()["data"]["shot"]["assets"]
        if item["asset_id"] == asset["id"]
    )
    assert deleted_reference_asset["reference_status"] == "ASSET_DELETED"
    assert asset["name"] not in deleted_reference.json()["data"]["video_prompt_preview"]
    restored_asset = await client.post(
        f"/api/v1/assets/{asset['id']}/restore",
        headers=headers,
    )
    assert restored_asset.status_code == 200
    restored_reference = await client.get(
        f"/api/v1/shots/{references.json()['data'][0]['shot_id']}",
        headers=headers,
    )
    restored_reference_asset = next(
        item
        for item in restored_reference.json()["data"]["shot"]["assets"]
        if item["asset_id"] == asset["id"]
    )
    assert restored_reference_asset["reference_status"] != "ASSET_DELETED"

    protected = await client.post(
        f"/api/v1/scripts/{script_id}/split-episodes",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "source_script_version": 2,
        },
    )
    assert protected.status_code == 409
    assert protected.json()["data"]["error_code"] == "RESOURCE_STATE_CONFLICT"

    costs = await client.get("/api/v1/costs", headers=headers)
    assert costs.status_code == 200
    assert costs.json()["data"]["total"] >= 2
    summary = await client.get("/api/v1/costs/summary?range=TODAY", headers=headers)
    assert summary.status_code == 200
    assert summary.json()["data"]["by_currency"]
    assert "from" in summary.json()["data"]
    assert "from_" not in summary.json()["data"]
    user = await session.scalar(
        select(User).where(User.phone == phone_for_account("workflow@example.com"))
    )
    assert user is not None
    session.add(
        CostRecord(
            user_id=user.id,
            project_id=uuid.UUID(project["id"]),
            provider="mock",
            model_name="mock-chat",
            model_type="LLM",
            usage_type="tokens",
            amount="2.00",
            currency="CNY",
            source="ESTIMATED",
        )
    )
    await session.commit()
    overview = await client.get(
        f"/api/v1/projects/{project['id']}/overview",
        headers=headers,
    )
    assert overview.status_code == 200
    assert overview.json()["data"]["episode_total"] == 3
    assert [item["currency"] for item in overview.json()["data"]["cost_by_currency"]] == [
        "CNY",
        "USD",
    ]

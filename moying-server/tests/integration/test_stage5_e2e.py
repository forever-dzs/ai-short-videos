"""阶段五全链路：小说到视频下载、任务中心、成本、删除和恢复。"""

from __future__ import annotations

import hashlib
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models.job import Job, ProviderTask
from app.db.models.media import MediaObject
from app.db.models.video import EpisodeVideo, VideoGenerationBatch, VideoSegment
from app.modules.jobs.service import JobService
from app.modules.provider_tasks.poller import ProviderPoller
from app.providers.registry import build_provider_registry
from app.tasks.handlers.build import build_handler_registry
from app.tasks.handlers.compose_video import ComposeEpisodeVideoHandler
from app.tasks.handlers.registry import WorkerJobContext
from app.tasks.handlers.video_generation import VideoGenerationHandler
from app.utils.datetime import utc_now
from tests.conftest import create_ready_model_config, register_and_login
from tests.integration.test_project_api import _create_project
from tests.integration.test_video_api import FakeFFmpeg


async def _run_standard_job(session, job_id: uuid.UUID, worker_id: str) -> None:
    service = JobService(session, get_settings())
    job = await service.claim_job(job_id, worker_id)
    assert job is not None
    handler = build_handler_registry(get_settings()).get(job.job_type)
    assert handler is not None
    context = WorkerJobContext(
        job_id=job.id,
        worker_id=worker_id,
        session=session,
        service=service,
    )
    output = await handler.execute(job, context)
    current = await session.get(Job, job.id, populate_existing=True)
    if current is not None and current.status == "RUNNING":
        await service.complete(job.id, worker_id, output_payload=output)


async def _create_model(client, headers, model_type: str, name: str) -> str:
    config = await create_ready_model_config(
        client,
        headers,
        model_type=model_type,
        model_name=name,
        api_key=f"{model_type.lower()}-secret",
    )
    return config["id"]


@pytest.mark.asyncio
async def test_stage5_full_chain_e2e(client, session, storage, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.tasks.handlers.build.build_storage_service",
        lambda _settings: storage,
    )
    login = await register_and_login(client, "stage5-e2e@example.com")
    token = login["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = await _create_project(client, token, "阶段五全链路")
    llm_model_id = await _create_model(client, headers, "LLM", "mock-chat")
    image_model_id = await _create_model(client, headers, "IMAGE", "mock-image")
    video_model_id = await _create_model(client, headers, "VIDEO", "mock-video")

    content = (
        "第一章 雪夜\n沈砚在长安雪夜遇见顾清欢。\n\n" "第二章 旧案\n两人追查旧案，冲突升级。"
    ).encode()
    checksum = hashlib.sha256(content).hexdigest()
    upload = await client.post(
        f"/api/v1/projects/{project['id']}/novels/upload",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "filename": "雪夜.txt",
            "content_type": "text/plain",
            "size_bytes": len(content),
            "sha256": checksum,
        },
    )
    assert upload.status_code == 200, upload.text
    ticket = upload.json()["data"]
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
    parsed = await client.post(
        f"/api/v1/novels/{ticket['novel_id']}/parse",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={"episode_count": 1},
    )
    assert parsed.status_code == 202, parsed.text
    await _run_standard_job(session, uuid.UUID(parsed.json()["data"]["job_id"]), "parse-worker")

    generated = await client.post(
        f"/api/v1/projects/{project['id']}/scripts/generate",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "novel_id": ticket["novel_id"],
            "model_config_id": llm_model_id,
            "episode_count": 1,
            "genre": "古风悬疑",
        },
    )
    assert generated.status_code == 202, generated.text
    await _run_standard_job(
        session,
        uuid.UUID(generated.json()["data"]["job_id"]),
        "script-worker",
    )
    scripts = await client.get(
        f"/api/v1/projects/{project['id']}/scripts",
        headers=headers,
    )
    script_id = scripts.json()["data"]["items"][0]["id"]
    split = await client.post(
        f"/api/v1/scripts/{script_id}/split-episodes",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "source_script_version": 1,
        },
    )
    assert split.status_code == 202, split.text
    await _run_standard_job(
        session,
        uuid.UUID(split.json()["data"]["job_id"]),
        "episode-worker",
    )
    episodes = await client.get(f"/api/v1/scripts/{script_id}/episodes", headers=headers)
    episode = episodes.json()["data"]["items"][0]
    storyboard = await client.post(
        f"/api/v1/episodes/{episode['id']}/split-shots",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "episode_version": 1,
            "target_duration_sec": 15,
            "default_shot_duration_sec": 5,
            "duration_strategy": "FIXED",
            "model_config_id": llm_model_id,
        },
    )
    assert storyboard.status_code == 202, storyboard.text
    await _run_standard_job(
        session,
        uuid.UUID(storyboard.json()["data"]["job_id"]),
        "storyboard-worker",
    )
    assets = await client.get(
        f"/api/v1/assets?project_id={project['id']}",
        headers=headers,
    )
    asset = assets.json()["data"]["items"][0]
    monkeypatch.setattr(
        "app.tasks.handlers.image_generation.build_storage_service",
        lambda _settings: storage,
    )
    image_job = await client.post(
        f"/api/v1/assets/{asset['id']}/generate-image",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "model_config_id": image_model_id,
            "prompt": "古风人物设定图",
            "force_new_version": True,
        },
    )
    assert image_job.status_code == 202, image_job.text
    await _run_standard_job(
        session,
        uuid.UUID(image_job.json()["data"]["job_id"]),
        "image-worker",
    )

    versions = await client.get(
        f"/api/v1/episodes/{episode['id']}/versions",
        headers=headers,
    )
    episode_version_id = versions.json()["data"]["items"][0]["id"]
    video_job = await client.post(
        f"/api/v1/episodes/{episode['id']}/generate-video",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "episode_version_id": episode_version_id,
            "model_config_id": video_model_id,
            "aspect_ratio": "9:16",
            "generation_strategy": "QUALITY",
            "prompt_override": None,
            "force_new_batch": True,
        },
    )
    assert video_job.status_code == 202, video_job.text
    video_job_id = uuid.UUID(video_job.json()["data"]["job_id"])
    service = JobService(session, get_settings())
    claimed = await service.claim_job(video_job_id, "video-worker")
    assert claimed is not None
    video_context = WorkerJobContext(
        job_id=claimed.id,
        worker_id="video-worker",
        session=session,
        service=service,
    )
    await VideoGenerationHandler(get_settings()).execute(claimed, video_context)
    tasks = list(
        (
            await session.scalars(select(ProviderTask).where(ProviderTask.job_id == video_job_id))
        ).all()
    )
    for task in tasks:
        task.next_poll_at = utc_now() - timedelta(seconds=1)
    await session.commit()
    await ProviderPoller(
        session,
        get_settings(),
        storage_factory=lambda: storage,
        registry=build_provider_registry(get_settings()),
    ).poll_once()
    batch = await session.scalar(
        select(VideoGenerationBatch).where(VideoGenerationBatch.job_id == video_job_id)
    )
    assert batch is not None
    segments = list(
        (
            await session.scalars(
                select(VideoSegment).where(VideoSegment.generation_batch_id == batch.id)
            )
        ).all()
    )
    assert segments and all(segment.status == "SUCCEEDED" for segment in segments)

    compose = await client.post(
        f"/api/v1/video-batches/{batch.id}/compose",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "segment_ids": [str(segment.id) for segment in segments],
            "audio_media_object_id": None,
            "resolution": "1080x1920",
            "frame_rate": 30,
            "audio_strategy": None,
            "subtitle_enabled": False,
            "subtitle_media_object_id": None,
        },
    )
    assert compose.status_code == 202, compose.text

    class ExistingTemp:
        def __enter__(self):
            return str(Path.cwd() / "tests")

        def __exit__(self, *_args):
            return None

    monkeypatch.setattr("tempfile.TemporaryDirectory", lambda **_kwargs: ExistingTemp())
    monkeypatch.setattr(Path, "write_bytes", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(Path, "read_bytes", lambda _self: b"episode-video-output")
    compose_job_id = uuid.UUID(compose.json()["data"]["job_id"])
    compose_service = JobService(session, get_settings())
    compose_job = await compose_service.claim_job(compose_job_id, "compose-worker")
    assert compose_job is not None
    compose_context = WorkerJobContext(
        job_id=compose_job.id,
        worker_id="compose-worker",
        session=session,
        service=compose_service,
    )
    compose_output = await ComposeEpisodeVideoHandler(
        get_settings().model_copy(update={"media_temp_dir": Path.cwd() / "tests"}),
        ffmpeg=FakeFFmpeg(),
        storage_factory=lambda: storage,
    ).execute(compose_job, compose_context)
    await compose_service.complete(
        compose_job.id,
        "compose-worker",
        output_payload=compose_output,
    )
    episode_video = await session.scalar(
        select(EpisodeVideo).where(EpisodeVideo.episode_id == uuid.UUID(episode["id"]))
    )
    assert episode_video is not None and episode_video.status == "READY"
    media = await session.get(MediaObject, episode_video.media_object_id)
    assert media is not None and media.label_status == "APPLIED"
    download = await client.get(f"/api/v1/videos/{episode_video.id}/download", headers=headers)
    assert download.status_code == 200, download.text

    jobs = await client.get("/api/v1/jobs?page=1&page_size=100", headers=headers)
    assert jobs.status_code == 200
    assert jobs.json()["data"]["total"] >= 5
    stats = await client.get("/api/v1/jobs/stats", headers=headers)
    assert stats.status_code == 200
    assert stats.json()["data"]["total_count"] == jobs.json()["data"]["total"]
    assert stats.json()["data"]["today_cost"]["by_currency"]
    costs = await client.get(f"/api/v1/jobs/{video_job_id}/costs", headers=headers)
    assert costs.status_code == 200
    assert costs.json()["data"]["items"]

    deleted = await client.delete(f"/api/v1/projects/{project['id']}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["status"] == "DELETED"
    restored = await client.post(
        f"/api/v1/projects/{project['id']}/restore",
        headers=headers,
    )
    assert restored.status_code == 200, restored.text

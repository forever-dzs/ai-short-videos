"""第四阶段视频生成、合成、视频库和 AIGC 门禁集成测试。"""

from __future__ import annotations

import hashlib
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.constants import ProviderTaskStatus
from app.core.security import encrypt_secret
from app.db.models.asset import AssetVersion
from app.db.models.cost import CostRecord
from app.db.models.episode import Episode, EpisodeVersion
from app.db.models.job import Job, ProviderTask
from app.db.models.media import MediaObject
from app.db.models.project import Project
from app.db.models.script import Script
from app.db.models.shot import Shot, ShotVersion
from app.db.models.user import ModelConfig, User
from app.db.models.video import EpisodeVideo, VideoGenerationBatch, VideoSegment
from app.media.ffmpeg_service import MediaProbe
from app.modules.jobs.service import JobService
from app.modules.provider_tasks.poller import ProviderPoller
from app.providers.registry import build_provider_registry
from app.tasks.handlers.compose_video import ComposeEpisodeVideoHandler
from app.tasks.handlers.image_generation import ImageGenerationHandler
from app.tasks.handlers.registry import WorkerJobContext
from app.tasks.handlers.video_generation import VideoGenerationHandler
from app.utils.datetime import utc_now
from tests.conftest import (
    create_ready_model_config,
    phone_for_account,
    register_and_login,
)
from tests.integration.test_project_api import _create_project


class FakeFFmpeg:
    async def compose(
        self,
        segment_paths,
        *,
        output_path,
        width,
        height,
        frame_rate=30,
        audio_path=None,
    ):
        assert segment_paths
        assert width == 1080
        assert height == 1920
        assert frame_rate == 30
        assert audio_path is None
        output_path.write_bytes(b"episode-video-output")
        return MediaProbe(duration_sec=8.0, width=1080, height=1920, codec="h264")


async def _seed_episode(session, login: dict, model_id: str):
    user = await session.scalar(
        select(User).where(User.phone == phone_for_account("video@example.com"))
    )
    assert user is not None
    project = Project(user_id=user.id, name="视频项目")
    session.add(project)
    await session.flush()
    script = Script(
        project_id=project.id,
        title="视频剧本",
        current_version=1,
        content_markdown="# 第一集",
        content_json={"episode": 1},
        content_hash=hashlib.sha256(b"script").hexdigest(),
        status="READY",
    )
    session.add(script)
    await session.flush()
    episode = Episode(
        project_id=project.id,
        script_id=script.id,
        episode_no=1,
        title="第一集",
        status="READY",
        current_version=1,
        target_duration_sec=8,
    )
    session.add(episode)
    await session.flush()
    version = EpisodeVersion(
        episode_id=episode.id,
        version_no=1,
        content_markdown="# 第一集内容",
        content_json={"scenes": []},
        content_hash=hashlib.sha256(b"episode").hexdigest(),
        target_duration_sec=8,
    )
    shot = Shot(
        project_id=project.id,
        episode_id=episode.id,
        shot_no=1,
        title="开场镜头",
        status="READY",
        current_version=1,
    )
    session.add_all([version, shot])
    await session.flush()
    shot_version = ShotVersion(
        shot_id=shot.id,
        version_no=1,
        scene_description="雨夜里的长街",
        dialogue="我们必须出发。",
        camera_movement="缓慢推进",
        image_prompt="雨夜长街",
        video_prompt="雨夜长街，人物向前走",
        duration_sec=8,
        shot_size="MEDIUM",
        review_status="APPROVED",
        source_episode_version_id=version.id,
        content_hash=hashlib.sha256(b"shot").hexdigest(),
    )
    session.add(shot_version)
    await session.commit()
    return user, project, episode, version, shot, shot_version


async def _create_video_model(client, headers) -> str:
    config = await create_ready_model_config(
        client,
        headers,
        model_type="VIDEO",
        model_name="mock-video",
        api_key="video-secret",
    )
    return config["id"]


async def _run_handler(session, handler, job_id: uuid.UUID, worker_id: str) -> dict | None:
    service = JobService(session, get_settings())
    job = await service.claim_job(job_id, worker_id)
    assert job is not None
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
    return output


@pytest.mark.asyncio
async def test_video_library_hides_segments_without_generated_media(
    client,
    session,
) -> None:
    login = await register_and_login(client, "video@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    user, project, episode, version, shot, shot_version = await _seed_episode(
        session,
        login,
        str(uuid.uuid4()),
    )
    batch = VideoGenerationBatch(
        user_id=user.id,
        project_id=project.id,
        episode_id=episode.id,
        source_episode_version_id=version.id,
        status="WAITING_PROVIDER",
        input_snapshot={"aspect_ratio": "9:16"},
    )
    session.add(batch)
    await session.flush()
    session.add(
        VideoSegment(
            generation_batch_id=batch.id,
            project_id=project.id,
            episode_id=episode.id,
            shot_id=shot.id,
            shot_version_id=shot_version.id,
            segment_no=1,
            status="PLANNED",
            duration_sec=5,
            aspect_ratio="9:16",
            input_snapshot={},
        )
    )
    await session.commit()

    response = await client.get("/api/v1/video-library", headers=headers)

    assert response.status_code == 200, response.text
    assert response.json()["data"]["total"] == 0


@pytest.mark.asyncio
async def test_episode_progress_uses_completed_shot_coverage(
    client,
    session,
) -> None:
    login = await register_and_login(client, "video@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    user, project, episode, version, shot, shot_version = await _seed_episode(
        session,
        login,
        str(uuid.uuid4()),
    )
    for shot_no in range(2, 5):
        extra_shot = Shot(
            project_id=project.id,
            episode_id=episode.id,
            shot_no=shot_no,
            title=f"镜头 {shot_no}",
            status="READY",
            current_version=1,
        )
        session.add(extra_shot)
        await session.flush()
        session.add(
            ShotVersion(
                shot_id=extra_shot.id,
                version_no=1,
                scene_description=f"场景 {shot_no}",
                duration_sec=8,
                shot_size="MEDIUM",
                review_status="APPROVED",
                source_episode_version_id=version.id,
                content_hash=hashlib.sha256(str(shot_no).encode()).hexdigest(),
            )
        )
    for episode_no in range(2, 9):
        session.add(
            Episode(
                project_id=project.id,
                script_id=episode.script_id,
                episode_no=episode_no,
                title=f"Episode {episode_no}",
                status="READY",
                current_version=1,
                target_duration_sec=8,
            )
        )
    batch = VideoGenerationBatch(
        user_id=user.id,
        project_id=project.id,
        episode_id=episode.id,
        source_episode_version_id=version.id,
        status="WAITING_PROVIDER",
        input_snapshot={"shot_ids": [str(shot.id)]},
    )
    session.add(batch)
    await session.flush()
    session.add(
        VideoSegment(
            generation_batch_id=batch.id,
            project_id=project.id,
            episode_id=episode.id,
            shot_id=shot.id,
            shot_version_id=shot_version.id,
            segment_no=1,
            status="SUCCEEDED",
            duration_sec=8,
            aspect_ratio="9:16",
            input_snapshot={},
        )
    )
    await session.commit()

    response = await client.get(
        f"/api/v1/scripts/{episode.script_id}/episodes",
        headers=headers,
    )

    assert response.status_code == 200, response.text
    item = response.json()["data"]["items"][0]
    assert item["video_shot_total"] == 4
    assert item["video_shot_completed"] == 1
    assert item["video_segment_total"] == 1
    assert item["progress"] == 25.0

    project_response = await client.get(
        f"/api/v1/projects/{project.id}",
        headers=headers,
    )
    assert project_response.status_code == 200, project_response.text
    project_data = project_response.json()["data"]
    assert project_data["storyboard_episode_completed"] == 1
    assert project_data["video_shot_completed"] == 1
    assert project_data["video_shot_total"] == 4
    assert project_data["progress"] == 3.13


@pytest.mark.asyncio
async def test_single_shot_uses_exact_duration_without_splitting(
    client,
    session,
) -> None:
    login = await register_and_login(client, "video@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    model_id = await _create_video_model(client, headers)
    _user, _project, episode, version, shot, shot_version = await _seed_episode(
        session,
        login,
        model_id,
    )
    shot_version.duration_sec = 14
    await session.commit()

    generated = await client.post(
        f"/api/v1/episodes/{episode.id}/generate-video",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "episode_version_id": str(version.id),
            "model_config_id": model_id,
            "shot_ids": [str(shot.id)],
            "allow_split": False,
            "aspect_ratio": "9:16",
            "generation_strategy": None,
            "prompt_override": None,
            "force_new_batch": False,
        },
    )
    assert generated.status_code == 202, generated.text
    job_id = uuid.UUID(generated.json()["data"]["job_id"])
    batch = await session.scalar(
        select(VideoGenerationBatch).where(VideoGenerationBatch.job_id == job_id)
    )
    assert batch is not None
    assert batch.input_snapshot["single_shot"] is True
    assert batch.input_snapshot["split_single_shot"] is False
    assert len(batch.input_snapshot["shots"]) == 1

    await _run_handler(
        session,
        VideoGenerationHandler(get_settings()),
        job_id,
        "single-shot-worker",
    )
    segments = list(
        (
            await session.scalars(
                select(VideoSegment).where(
                    VideoSegment.generation_batch_id == batch.id,
                )
            )
        ).all()
    )
    assert len(segments) == 1
    assert segments[0].shot_id == shot.id
    assert segments[0].duration_sec == 14


@pytest.mark.asyncio
async def test_single_shot_requires_confirmation_before_auto_split(
    client,
    session,
) -> None:
    login = await register_and_login(client, "video@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    user, _project, episode, version, shot, shot_version = await _seed_episode(
        session,
        login,
        str(uuid.uuid4()),
    )
    shot_version.duration_sec = 14
    config = ModelConfig(
        user_id=user.id,
        provider="custom-http",
        model_type="VIDEO",
        model_name="cogvideox-flash",
        base_url=None,
        protocol_config={
            "schema_version": "1.0",
            "endpoint_url": "https://1.1.1.1/videos/generations",
            "method": "POST",
            "request_template": {
                "model": "{{model_name}}",
                "prompt": "{{prompt}}",
            },
            "response_mapping": {"error_message_path": "error.message"},
            "video": {
                "query_url": "https://1.1.1.1/async-result/{{task_id}}",
                "task_id_path": "id",
                "status_path": "task_status",
                "result_url_path": "video_result.0.url",
                "status_mapping": {
                    "processing": "RUNNING",
                    "success": "SUCCEEDED",
                    "fail": "FAILED",
                },
                "supported_durations": [5],
            },
        },
        api_key_encrypted=encrypt_secret("test-key", get_settings()),
        enabled=True,
        is_default=True,
        last_test_status="SUCCEEDED",
    )
    session.add(config)
    await session.commit()

    payload = {
        "episode_version_id": str(version.id),
        "model_config_id": str(config.id),
        "shot_ids": [str(shot.id)],
        "allow_split": False,
        "aspect_ratio": "9:16",
        "generation_strategy": None,
        "prompt_override": None,
        "force_new_batch": False,
    }
    rejected = await client.post(
        f"/api/v1/episodes/{episode.id}/generate-video",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json=payload,
    )
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["data"]["error_code"] == "VIDEO_DURATION_UNSUPPORTED"

    payload["allow_split"] = True
    accepted = await client.post(
        f"/api/v1/episodes/{episode.id}/generate-video",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json=payload,
    )
    assert accepted.status_code == 202, accepted.text
    job_id = uuid.UUID(accepted.json()["data"]["job_id"])
    batch = await session.scalar(
        select(VideoGenerationBatch).where(VideoGenerationBatch.job_id == job_id)
    )
    assert batch is not None
    assert batch.input_snapshot["split_single_shot"] is True
    assert batch.input_snapshot["supported_video_durations"] == ["5"]


@pytest.mark.asyncio
async def test_stage4_video_generation_poll_compose_and_library(
    client,
    session,
    storage,
    monkeypatch,
) -> None:
    login = await register_and_login(client, "video@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    model_id = await _create_video_model(client, headers)
    _user, project, episode, version, shot, _shot_version = await _seed_episode(
        session,
        login,
        model_id,
    )
    generated = await client.post(
        f"/api/v1/episodes/{episode.id}/generate-video",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "episode_version_id": str(version.id),
            "model_config_id": model_id,
            "aspect_ratio": "9:16",
            "generation_strategy": "QUALITY",
            "prompt_override": None,
            "force_new_batch": False,
        },
    )
    assert generated.status_code == 202, generated.text
    job_id = uuid.UUID(generated.json()["data"]["job_id"])
    video_job = await session.get(Job, job_id)
    assert video_job is not None
    assert video_job.input_payload["episode_id"] == str(episode.id)
    batch = await session.scalar(
        select(VideoGenerationBatch).where(VideoGenerationBatch.job_id == job_id)
    )
    assert batch is not None
    await _run_handler(
        session,
        VideoGenerationHandler(get_settings()),
        job_id,
        "video-worker",
    )
    tasks = list(
        (await session.scalars(select(ProviderTask).where(ProviderTask.job_id == job_id))).all()
    )
    assert tasks and all(task.status == ProviderTaskStatus.SUBMITTED.value for task in tasks)
    tasks[0].status = ProviderTaskStatus.UNKNOWN.value
    for task in tasks:
        task.next_poll_at = utc_now() - timedelta(seconds=1)
    await session.commit()
    polled = await ProviderPoller(
        session,
        get_settings(),
        storage_factory=lambda: storage,
        registry=build_provider_registry(get_settings()),
    ).poll_once()
    assert polled["succeeded"] == len(tasks)
    done_job = await session.get(Job, job_id, populate_existing=True)
    assert done_job is not None and done_job.status == "SUCCEEDED"
    segments = list(
        (
            await session.scalars(
                select(VideoSegment).where(VideoSegment.generation_batch_id == batch.id)
            )
        ).all()
    )
    assert segments and all(segment.status == "SUCCEEDED" for segment in segments)
    assert all(segment.media_object_id for segment in segments)
    media = await session.get(MediaObject, segments[0].media_object_id)
    assert media is not None and media.label_status == "APPLIED"
    assert media.derived_from_media_object_id is not None
    cost = await session.scalar(
        select(CostRecord).where(CostRecord.job_id == job_id, CostRecord.model_type == "VIDEO")
    )
    assert cost is not None and cost.video_seconds is not None

    listed = await client.get(
        f"/api/v1/projects/{project.id}/videos",
        headers=headers,
    )
    assert listed.status_code == 200, listed.text
    items = listed.json()["data"]["items"]
    assert items[0]["resource_type"] == "SEGMENT"
    assert items[0]["data"]["label_status"] == "APPLIED"
    assert items[0]["data"]["preview_url"]
    filtered = await client.get(
        f"/api/v1/projects/{project.id}/videos",
        headers=headers,
        params={"shot_id": str(shot.id)},
    )
    assert filtered.status_code == 200, filtered.text
    filtered_items = filtered.json()["data"]["items"]
    assert filtered_items
    assert all(item["resource_type"] == "SEGMENT" for item in filtered_items)
    assert all(item["data"]["shot_id"] == str(shot.id) for item in filtered_items)
    segment_id = segments[0].id
    deleted_segment = await client.delete(
        f"/api/v1/video-segments/{segment_id}",
        headers=headers,
    )
    assert deleted_segment.status_code == 200
    hidden_segment = await client.get(
        f"/api/v1/video-segments/{segment_id}",
        headers=headers,
    )
    assert hidden_segment.status_code == 404
    restored_segment = await client.post(
        f"/api/v1/video-segments/{segment_id}/restore",
        headers=headers,
    )
    assert restored_segment.status_code == 200

    composed = await client.post(
        f"/api/v1/video-batches/{batch.id}/compose",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "segment_ids": [str(segment.id) for segment in segments],
            "audio_media_object_id": None,
            "resolution": "1080x1920",
            "frame_rate": 30,
            "audio_strategy": "KEEP",
            "subtitle_enabled": False,
            "subtitle_media_object_id": None,
        },
    )
    assert composed.status_code == 202, composed.text
    compose_job_id = uuid.UUID(composed.json()["data"]["job_id"])
    episode_video = await session.scalar(
        select(EpisodeVideo).where(EpisodeVideo.user_id == _user.id)
    )
    assert episode_video is not None

    class ExistingTemp:
        def __enter__(self):
            return str(Path.cwd() / "tests")

        def __exit__(self, *_args):
            return None

    monkeypatch.setattr("tempfile.TemporaryDirectory", lambda **_kwargs: ExistingTemp())
    monkeypatch.setattr(Path, "write_bytes", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(Path, "read_bytes", lambda _self: b"episode-video-output")
    compose_settings = get_settings().model_copy(update={"media_temp_dir": Path.cwd() / "tests"})
    await _run_handler(
        session,
        ComposeEpisodeVideoHandler(
            compose_settings,
            ffmpeg=FakeFFmpeg(),
            storage_factory=lambda: storage,
        ),
        compose_job_id,
        "compose-worker",
    )
    video = await session.get(EpisodeVideo, episode_video.id, populate_existing=True)
    assert video is not None and video.status == "READY"
    assert video.media_object_id
    detail = await client.get(f"/api/v1/videos/{video.id}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["downloadable"] is True
    download = await client.get(f"/api/v1/videos/{video.id}/download", headers=headers)
    assert download.status_code == 200, download.text
    assert download.json()["data"]["download_url"].startswith("memory://")
    library = await client.get(
        f"/api/v1/projects/{project.id}/videos",
        headers=headers,
    )
    assert {item["resource_type"] for item in library.json()["data"]["items"]} == {
        "SEGMENT",
        "EPISODE_VIDEO",
    }

    deleted = await client.delete(f"/api/v1/videos/{video.id}", headers=headers)
    assert deleted.status_code == 200
    restored = await client.post(f"/api/v1/videos/{video.id}/restore", headers=headers)
    assert restored.status_code == 200

    second = await register_and_login(client, "video-other@example.com")
    client.cookies.clear()
    denied = await client.get(
        f"/api/v1/videos/{video.id}",
        headers={"Authorization": f"Bearer {second['access_token']}"},
    )
    assert denied.status_code == 404
    denied_download = await client.get(
        f"/api/v1/videos/{video.id}/download",
        headers={"Authorization": f"Bearer {second['access_token']}"},
    )
    assert denied_download.status_code == 404


@pytest.mark.asyncio
async def test_image_generation_uses_adapter_derived_media_and_cost(
    client,
    session,
    storage,
    monkeypatch,
) -> None:
    login = await register_and_login(client, "image@example.com")
    token = login["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = await _create_project(client, token, "图片项目")
    image_model = await create_ready_model_config(
        client,
        headers,
        model_type="IMAGE",
        model_name="mock-image",
        api_key="image-secret",
    )
    asset = await client.post(
        "/api/v1/assets",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "project_id": project["id"],
            "source_script_id": None,
            "asset_type": "CHARACTER",
            "name": "角色图",
            "description": "测试角色",
            "prompt": "角色设定图",
            "metadata": {},
        },
    )
    assert asset.status_code == 201, asset.text
    asset_id = asset.json()["data"]["id"]
    generated = await client.post(
        f"/api/v1/assets/{asset_id}/generate-image",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "model_config_id": image_model["id"],
            "prompt": "角色设定图，正面全身",
            "force_new_version": True,
        },
    )
    assert generated.status_code == 202, generated.text
    monkeypatch.setattr(
        "app.tasks.handlers.image_generation.build_storage_service",
        lambda _settings: storage,
    )
    job_id = uuid.UUID(generated.json()["data"]["job_id"])
    await _run_handler(
        session,
        ImageGenerationHandler(get_settings()),
        job_id,
        "image-worker",
    )
    version = await session.scalar(
        select(AssetVersion).where(AssetVersion.generation_job_id == job_id)
    )
    assert version is not None and version.media_object_id
    assert "上半部分为三视图" in version.prompt
    assert version.metadata_["base_prompt"] == "角色设定图，正面全身"
    assert version.metadata_["prompt_layout"] == "CHARACTER_SHEET"
    media = await session.get(MediaObject, version.media_object_id)
    assert media is not None
    assert media.label_status == "APPLIED"
    assert media.derived_from_media_object_id is not None
    cost = await session.scalar(
        select(CostRecord).where(CostRecord.job_id == job_id, CostRecord.model_type == "IMAGE")
    )
    assert cost is not None and cost.image_count == 1


@pytest.mark.asyncio
async def test_compose_rejects_cross_batch_and_aigc_failure_blocks_download(
    client,
    session,
    storage,
) -> None:
    login = await register_and_login(client, "video@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    model_id = await _create_video_model(client, headers)
    user, project, episode, version, shot, shot_version = await _seed_episode(
        session,
        login,
        model_id,
    )
    media = MediaObject(
        user_id=user.id,
        project_id=project.id,
        bucket=storage.bucket,
        storage_key="videos/source.mp4",
        mime_type="video/mp4",
        size_bytes=4,
        media_type="VIDEO_SEGMENT",
        status="READY",
        aigc_label_required=True,
        label_status="APPLIED",
        label_policy_version="policy-v1",
        label_applied_at=utc_now(),
        content_identifier="aigc-source",
    )
    storage.put(media.storage_key, b"data", "video/mp4")
    session.add(media)
    await session.flush()
    batches = []
    segments = []
    for _index in range(2):
        batch = VideoGenerationBatch(
            user_id=user.id,
            project_id=project.id,
            episode_id=episode.id,
            source_episode_version_id=version.id,
            status="COMPLETED",
            input_snapshot={"aspect_ratio": "9:16"},
        )
        session.add(batch)
        await session.flush()
        segment = VideoSegment(
            generation_batch_id=batch.id,
            project_id=project.id,
            episode_id=episode.id,
            shot_id=shot.id,
            shot_version_id=shot_version.id,
            segment_no=1,
            media_object_id=media.id,
            status="SUCCEEDED",
            duration_sec=5,
            aspect_ratio="9:16",
            input_snapshot={"prompt": "test"},
        )
        session.add(segment)
        batches.append(batch)
        segments.append(segment)
    await session.commit()
    rejected = await client.post(
        f"/api/v1/video-batches/{batches[0].id}/compose",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "segment_ids": [str(segments[0].id), str(segments[1].id)],
            "audio_media_object_id": None,
            "resolution": "1080x1920",
            "frame_rate": 30,
            "audio_strategy": "KEEP",
            "subtitle_enabled": False,
            "subtitle_media_object_id": None,
        },
    )
    assert rejected.status_code == 422

    failed_media = MediaObject(
        user_id=user.id,
        project_id=project.id,
        bucket=storage.bucket,
        storage_key="videos/failed.mp4",
        mime_type="video/mp4",
        size_bytes=6,
        media_type="EPISODE_VIDEO",
        status="READY",
        aigc_label_required=True,
        label_status="FAILED",
        label_policy_version="policy-v1",
    )
    session.add(failed_media)
    await session.flush()
    video = EpisodeVideo(
        user_id=user.id,
        project_id=project.id,
        episode_id=episode.id,
        generation_batch_id=batches[0].id,
        media_object_id=failed_media.id,
        status="READY",
    )
    session.add(video)
    await session.commit()
    blocked = await client.get(f"/api/v1/videos/{video.id}/download", headers=headers)
    assert blocked.status_code == 403
    assert blocked.json()["data"]["error_code"] == "AIGC_LABEL_FAILED"
    preview = await client.get(f"/api/v1/videos/{video.id}", headers=headers)
    assert preview.status_code == 200
    assert preview.json()["data"]["preview_url"] is None
    assert preview.json()["data"]["downloadable"] is False

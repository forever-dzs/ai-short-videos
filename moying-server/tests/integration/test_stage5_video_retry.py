"""视频 Job 多代重试和新批次产物复用。"""

from __future__ import annotations

import hashlib
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models.episode import Episode, EpisodeVersion
from app.db.models.job import Job, ProviderTask
from app.db.models.media import MediaObject
from app.db.models.project import Project
from app.db.models.script import Script
from app.db.models.shot import Shot, ShotVersion
from app.db.models.user import User
from app.db.models.video import VideoGenerationBatch, VideoSegment
from app.modules.jobs.service import JobService
from app.tasks.handlers.registry import WorkerJobContext
from app.tasks.handlers.video_generation import VideoGenerationHandler
from app.utils.datetime import utc_now
from tests.integration.test_job_service import RecordingBus


async def _seed_retry_chain(session):
    user = User(phone=f"{uuid.uuid4()}@example.com", password_hash="x")
    session.add(user)
    await session.flush()
    project = Project(user_id=user.id, name="重试项目")
    session.add(project)
    await session.flush()
    script = Script(
        project_id=project.id,
        title="重试剧本",
        current_version=1,
        content_markdown="#",
        content_json={},
        content_hash=hashlib.sha256(b"s").hexdigest(),
    )
    session.add(script)
    await session.flush()
    episode = Episode(
        project_id=project.id,
        script_id=script.id,
        episode_no=1,
        title="第一集",
        current_version=1,
        target_duration_sec=10,
    )
    session.add(episode)
    await session.flush()
    episode_version = EpisodeVersion(
        episode_id=episode.id,
        version_no=1,
        content_markdown="#",
        content_json={},
        content_hash=hashlib.sha256(b"e").hexdigest(),
        target_duration_sec=10,
    )
    shot = Shot(
        project_id=project.id,
        episode_id=episode.id,
        shot_no=1,
        title="镜头",
        current_version=1,
    )
    session.add_all([episode_version, shot])
    await session.flush()
    shot_version = ShotVersion(
        shot_id=shot.id,
        version_no=1,
        scene_description="场景",
        video_prompt="画面",
        duration_sec=10,
        review_status="APPROVED",
        source_episode_version_id=episode_version.id,
        content_hash=hashlib.sha256(b"v").hexdigest(),
    )
    session.add(shot_version)
    await session.flush()
    original_job = Job(
        user_id=user.id,
        project_id=project.id,
        job_type="VIDEO_GENERATION_BATCH",
        status="FAILED",
        error_code="PROVIDER_TASK_FAILED",
        error_message="failed",
        finished_at=utc_now(),
        input_payload={
            "batch_id": str(uuid.uuid4()),
            "shots": [
                {
                    "shot_id": str(shot.id),
                    "shot_version_id": str(shot_version.id),
                    "duration_sec": 10,
                    "scene_description": "场景",
                    "video_prompt": "画面",
                    "asset_version_ids": [],
                }
            ],
            "aspect_ratio": "9:16",
            "prompt_override": None,
            "model_config_snapshot": {
                "model_config_id": str(uuid.uuid4()),
                "provider": "mock",
                "model_name": "video",
                "model_type": "VIDEO",
            },
        },
    )
    session.add(original_job)
    await session.flush()
    original_job.input_payload = {
        **original_job.input_payload,
        "batch_id": str(uuid.uuid4()),
    }
    original_batch = VideoGenerationBatch(
        user_id=user.id,
        project_id=project.id,
        episode_id=episode.id,
        source_episode_version_id=episode_version.id,
        job_id=original_job.id,
        status="FAILED",
        input_snapshot={
            **original_job.input_payload,
            "episode_version_id": str(episode_version.id),
        },
    )
    session.add(original_batch)
    await session.flush()
    original_job.input_payload = {
        **original_job.input_payload,
        "batch_id": str(original_batch.id),
    }
    media = MediaObject(
        user_id=user.id,
        project_id=project.id,
        bucket="test",
        storage_key="retry/success.mp4",
        mime_type="video/mp4",
        size_bytes=10,
        media_type="VIDEO_SEGMENT",
        status="READY",
        aigc_label_required=True,
        label_status="APPLIED",
        label_policy_version="v1",
        label_applied_at=utc_now(),
    )
    session.add(media)
    await session.flush()
    snapshot = {
        "prompt": "画面",
        "asset_version_ids": [],
        "target_duration_sec": "5",
        "aspect_ratio": "9:16",
        "provider": "mock",
        "model": "video",
        "model_config_snapshot": original_job.input_payload["model_config_snapshot"],
        "model_parameters": {},
        "reference_media": [],
        "price_version": None,
    }
    successful = VideoSegment(
        generation_batch_id=original_batch.id,
        project_id=project.id,
        episode_id=episode.id,
        shot_id=shot.id,
        shot_version_id=shot_version.id,
        segment_no=1,
        media_object_id=media.id,
        status="SUCCEEDED",
        duration_sec=5,
        aspect_ratio="9:16",
        input_snapshot=snapshot,
    )
    failed_segment = VideoSegment(
        generation_batch_id=original_batch.id,
        project_id=project.id,
        episode_id=episode.id,
        shot_id=shot.id,
        shot_version_id=shot_version.id,
        segment_no=2,
        status="FAILED",
        duration_sec=5,
        aspect_ratio="9:16",
        input_snapshot={**snapshot, "prompt": "画面第二段"},
    )
    session.add_all([successful, failed_segment])
    await session.commit()
    return original_job, original_batch, successful, failed_segment


@pytest.mark.asyncio
async def test_video_retry_creates_new_batches_and_reuses_only_success(session) -> None:
    original_job, original_batch, successful, failed_segment = await _seed_retry_chain(session)
    service = JobService(session, get_settings(), RecordingBus())
    retry_one, _event = await service.retry_job_in_transaction(
        original_job.id, original_job.user_id
    )
    await session.flush()
    batch_one = await session.scalar(
        select(VideoGenerationBatch).where(VideoGenerationBatch.job_id == retry_one.id)
    )
    assert batch_one is not None
    assert batch_one.retry_of_batch_id == original_batch.id
    segments_one = list(
        (
            await session.scalars(
                select(VideoSegment)
                .where(VideoSegment.generation_batch_id == batch_one.id)
                .order_by(VideoSegment.segment_no)
            )
        ).all()
    )
    assert len(segments_one) == 1
    assert segments_one[0].reused_from_segment_id == successful.id
    assert segments_one[0].media_object_id == successful.media_object_id
    assert segments_one[0].provider_task_id is None
    assert failed_segment.provider_task_id is None
    context = WorkerJobContext(
        job_id=retry_one.id,
        worker_id="retry-worker",
        session=session,
        service=service,
    )
    model = SimpleNamespace(
        config=SimpleNamespace(provider="mock", model_name="video", id=uuid.uuid4()),
        snapshot=retry_one.input_payload["model_config_snapshot"],
    )
    planned = await VideoGenerationHandler(
        get_settings().model_copy(update={"video_duration_tiers": "5"})
    )._ensure_segments(
        retry_one,
        batch_one,
        model,
        context,
    )
    assert len(planned) == 2
    assert planned[0].reused_from_segment_id == successful.id
    assert planned[1].status == "PLANNED"

    retry_one.status = "FAILED"
    retry_one.error_code = "PROVIDER_TASK_FAILED"
    retry_one.finished_at = utc_now()
    await session.commit()
    retry_two, _event = await service.retry_job_in_transaction(retry_one.id, retry_one.user_id)
    await session.flush()
    batch_two = await session.scalar(
        select(VideoGenerationBatch).where(VideoGenerationBatch.job_id == retry_two.id)
    )
    assert batch_two is not None
    assert batch_two.retry_of_batch_id == batch_one.id
    segment_two = await session.scalar(
        select(VideoSegment).where(VideoSegment.generation_batch_id == batch_two.id)
    )
    assert segment_two is not None
    assert segment_two.reused_from_segment_id == segments_one[0].id


@pytest.mark.asyncio
async def test_video_retry_rejects_unreconciled_unknown_provider_task(session) -> None:
    original_job, _batch, _successful, failed_segment = await _seed_retry_chain(session)
    task = ProviderTask(
        job_id=original_job.id,
        provider="mock",
        model_name="video",
        provider_task_id="unknown-retry-task",
        status="UNKNOWN",
        request_payload={"segment_id": str(failed_segment.id)},
    )
    session.add(task)
    await session.commit()
    service = JobService(session, get_settings(), RecordingBus())
    with pytest.raises(Exception) as error:
        await service.retry_job_in_transaction(original_job.id, original_job.user_id)
    assert getattr(error.value, "error_code", None) == "PROVIDER_TIMEOUT_UNKNOWN"

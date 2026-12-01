"""第四阶段 Provider、规划、UNKNOWN 对账、FFmpeg 和媒体引用保护。"""

from __future__ import annotations

import hashlib
import uuid
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.config import get_settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.db.models.episode import Episode, EpisodeVersion
from app.db.models.job import Job, ProviderTask
from app.db.models.media import MediaObject
from app.db.models.novel import Novel
from app.db.models.project import Project
from app.db.models.script import Script
from app.db.models.shot import Shot, ShotVersion
from app.db.models.user import User
from app.db.models.video import EpisodeVideo, VideoGenerationBatch, VideoSegment
from app.media.ffmpeg_service import FFmpegService
from app.media.reference_service import MediaReferenceService
from app.media.segment_planner import SegmentPlanner
from app.modules.jobs.service import JobService
from app.modules.provider_tasks.poller import ProviderPoller
from app.modules.provider_tasks.service import ProviderTaskService
from app.providers.base import (
    ImageRequest,
    MediaUsage,
    VideoQueryResult,
    VideoSubmitRequest,
)
from app.providers.mock import MockProviderAdapter
from app.tasks.handlers.compose_video import ComposeEpisodeVideoHandler
from app.tasks.handlers.registry import WorkerJobContext
from app.tasks.handlers.video_generation import VideoGenerationHandler
from app.utils.datetime import utc_now


class FailingRegistry:
    def get(self, _name):
        raise AssertionError("UNKNOWN 无外部 ID 时不得查询或重提")


class QueryFailingRegistry:
    def get(self, _name):
        class Adapter:
            async def query_video(self, _task_id):
                raise TimeoutError("query timeout")

        return Adapter()


class SuccessRegistry:
    def get(self, _name):
        class Adapter:
            async def query_video(self, task_id):
                return VideoQueryResult(
                    status="SUCCEEDED",
                    result_url=f"mock://{task_id}",
                    result_payload={"task_id": task_id},
                    usage=MediaUsage(
                        video_seconds=Decimal("5"),
                        amount=Decimal("0.25"),
                        currency="USD",
                        source="PROVIDER_REPORTED",
                    ),
                )

        return Adapter()

    def get_for_model_type(self, name, _model_type):
        return self.get(name)


class FakeProcess:
    def __init__(self, returncode: int, stdout: bytes = b"", stderr: bytes = b"") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr

    async def communicate(self):
        return self.stdout, self.stderr

    def kill(self):
        return None

    async def wait(self):
        return self.returncode


async def _seed_segment(session, storage):
    user = User(
        phone=f"{uuid.uuid4()}@example.com",
        password_hash="x",
    )
    session.add(user)
    await session.flush()
    project = Project(user_id=user.id, name="Stage4")
    session.add(project)
    await session.flush()
    script = Script(
        project_id=project.id,
        title="剧本",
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
        target_duration_sec=5,
    )
    session.add(episode)
    await session.flush()
    episode_version = EpisodeVersion(
        episode_id=episode.id,
        version_no=1,
        content_markdown="#",
        content_json={},
        content_hash=hashlib.sha256(b"e").hexdigest(),
        target_duration_sec=5,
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
        video_prompt="视频",
        duration_sec=5,
        review_status="APPROVED",
        source_episode_version_id=episode_version.id,
        content_hash=hashlib.sha256(b"v").hexdigest(),
    )
    session.add(shot_version)
    await session.flush()
    batch = VideoGenerationBatch(
        user_id=user.id,
        project_id=project.id,
        episode_id=episode.id,
        source_episode_version_id=episode_version.id,
        status="PLANNING",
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
        status="PLANNED",
        duration_sec=5,
        aspect_ratio="9:16",
        input_snapshot={"prompt": "镜头视频", "reference_media": []},
    )
    session.add(segment)
    job = Job(
        user_id=user.id,
        project_id=project.id,
        job_type="VIDEO_GENERATION_BATCH",
        status="PENDING",
        input_payload={},
    )
    session.add(job)
    await session.flush()
    batch.job_id = job.id
    await session.commit()
    return user, project, batch, segment, job


@pytest.mark.asyncio
async def test_mock_image_and_video_provider_normal_paths() -> None:
    adapter = MockProviderAdapter()
    image = await adapter.generate_image(
        ImageRequest(
            provider="mock",
            model_name="image",
            api_key="secret",
            base_url=None,
            prompt="a scene",
            metadata={},
        )
    )
    assert image.content.startswith(b"\x89PNG")
    assert image.usage.image_count == 1
    submitted = await adapter.submit_video(
        VideoSubmitRequest(
            provider="mock",
            model_name="video",
            api_key="secret",
            base_url=None,
            prompt="shot",
            duration_sec=5,
            aspect_ratio="9:16",
            reference_media=[],
            metadata={},
        )
    )
    queried = await adapter.query_video(submitted.provider_task_id)
    assert queried.status == "SUCCEEDED"
    assert queried.usage is not None


def test_segment_planner_uses_configured_tiers() -> None:
    settings = get_settings().model_copy(update={"video_duration_tiers": "4,8"})
    plans = SegmentPlanner(settings).plan(
        [
            {
                "shot_id": str(uuid.uuid4()),
                "shot_version_id": str(uuid.uuid4()),
                "duration_sec": 12,
                "scene_description": "scene",
                "video_prompt": "prompt",
                "asset_version_ids": ["asset-1"],
            }
        ],
        aspect_ratio="9:16",
    )
    assert [str(item.duration_sec) for item in plans] == ["8", "4"]
    assert [item.segment_no for item in plans] == [1, 2]
    assert all(item.aspect_ratio == "9:16" for item in plans)


@pytest.mark.asyncio
async def test_unknown_provider_task_is_reconciled_not_resubmitted(
    session,
    storage,
) -> None:
    _user, project, _batch, segment, job = await _seed_segment(session, storage)
    job.status = "WAITING_PROVIDER"
    job.worker_id = "worker"
    task = ProviderTask(
        job_id=job.id,
        provider="mock",
        model_name="video",
        provider_task_id=None,
        status="UNKNOWN",
        request_payload={"segment_id": str(segment.id)},
        next_poll_at=utc_now() - timedelta(seconds=1),
    )
    session.add(task)
    await session.commit()
    result = await ProviderPoller(
        session,
        get_settings(),
        storage_factory=lambda: storage,
        registry=FailingRegistry(),
    ).poll_once()
    assert result["unknown"] == 1
    refreshed = await session.get(ProviderTask, task.id, populate_existing=True)
    assert refreshed is not None
    assert refreshed.status == "UNKNOWN"
    assert refreshed.provider_task_id is None
    with pytest.raises(AppError) as error:
        ProviderTaskService.assert_can_submit(refreshed)
    assert error.value.error_code == ErrorCode.PROVIDER_TIMEOUT_UNKNOWN


@pytest.mark.asyncio
async def test_video_handler_ambiguous_submit_enters_unknown_and_never_repeats(
    session,
    storage,
) -> None:
    _user, _project, _batch, segment, job = await _seed_segment(session, storage)
    submit_count = 0

    class TimeoutAdapter:
        async def submit_video(self, _request):
            nonlocal submit_count
            submit_count += 1
            raise TimeoutError("timeout")

    config = SimpleNamespace(
        id=uuid.uuid4(),
        provider="mock",
        model_name="video",
        base_url=None,
    )
    model = SimpleNamespace(config=config, adapter=TimeoutAdapter(), api_key="secret")
    service = JobService(session, get_settings())
    context = WorkerJobContext(
        job_id=job.id,
        worker_id="worker",
        session=session,
        service=service,
    )
    handler = VideoGenerationHandler(get_settings())
    tasks = ProviderTaskService(session, get_settings())
    await handler._submit_segment_if_needed(
        job=job,
        segment=segment,
        model=model,
        tasks=tasks,
        context=context,
    )
    assert submit_count == 1
    assert segment.status == "WAITING_PROVIDER"
    task = await session.get(ProviderTask, segment.provider_task_id)
    assert task is not None and task.status == "UNKNOWN"
    await handler._submit_segment_if_needed(
        job=job,
        segment=segment,
        model=model,
        tasks=tasks,
        context=context,
    )
    assert submit_count == 1


@pytest.mark.asyncio
async def test_video_handler_retries_known_rate_limit_once(monkeypatch) -> None:
    calls = 0

    class RateLimitedAdapter:
        max_submissions_per_minute = 4

        async def submit_video(self, _request):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise AppError(
                    429,
                    ErrorCode.PROVIDER_RATE_LIMITED,
                    "rate limited",
                    retryable=True,
                )
            return {"provider_task_id": "task-1"}

    async def no_sleep(_seconds):
        return None

    class Context:
        async def check_cancel(self):
            return None

    monkeypatch.setattr("app.tasks.handlers.video_generation.asyncio.sleep", no_sleep)
    result = await VideoGenerationHandler(get_settings())._submit_video_with_rate_limit(
        model=SimpleNamespace(adapter=RateLimitedAdapter()),
        request=SimpleNamespace(),
        context=Context(),
        submission_gate={},
    )
    assert result == {"provider_task_id": "task-1"}
    assert calls == 2


def test_video_handler_detects_private_reference_urls() -> None:
    handler = VideoGenerationHandler(
        get_settings().model_copy(update={"minio_endpoint": "minio:9000"})
    )
    assert handler._is_private_reference_url("http://localhost:9000/image.png")
    assert handler._is_private_reference_url("http://127.0.0.1:9000/image.png")
    assert handler._is_private_reference_url("http://192.168.1.8/image.png")
    assert handler._is_private_reference_url("http://minio:9000/image.png")
    assert handler._is_private_reference_url(
        "http://host.docker.internal:9000/image.png"
    )
    assert not handler._is_private_reference_url("https://cdn.example.com/image.png")


@pytest.mark.asyncio
async def test_provider_poll_failure_becomes_unknown_with_backoff(session, storage) -> None:
    _user, _project, _batch, segment, job = await _seed_segment(session, storage)
    job.status = "WAITING_PROVIDER"
    job.worker_id = "worker"
    task = ProviderTask(
        job_id=job.id,
        provider="mock",
        model_name="video",
        provider_task_id="external-1",
        status="SUBMITTED",
        request_payload={"segment_id": str(segment.id)},
        next_poll_at=utc_now() - timedelta(seconds=1),
    )
    session.add(task)
    await session.commit()
    result = await ProviderPoller(
        session,
        get_settings(),
        storage_factory=lambda: storage,
        registry=QueryFailingRegistry(),
    ).poll_once()
    assert result["unknown"] == 1
    refreshed = await session.get(ProviderTask, task.id, populate_existing=True)
    assert refreshed is not None
    assert refreshed.status == "UNKNOWN"
    assert refreshed.error_code == ErrorCode.PROVIDER_TIMEOUT_UNKNOWN
    assert refreshed.next_poll_at is not None


@pytest.mark.asyncio
async def test_provider_success_with_label_failure_fails_job_but_keeps_media(
    session,
    storage,
) -> None:
    _user, _project, _batch, segment, job = await _seed_segment(session, storage)
    job.status = "WAITING_PROVIDER"
    job.worker_id = "worker"
    task = ProviderTask(
        job_id=job.id,
        provider="mock",
        model_name="video",
        provider_task_id="external-label-failure",
        status="SUBMITTED",
        request_payload={"segment_id": str(segment.id)},
        next_poll_at=utc_now() - timedelta(seconds=1),
    )
    session.add(task)
    await session.commit()
    result = await ProviderPoller(
        session,
        get_settings(),
        storage_factory=lambda: storage,
        registry=SuccessRegistry(),
        labeler=lambda _data, _media: (_ for _ in ()).throw(ValueError("label failed")),
    ).poll_once()
    assert result["jobs_failed"] == 1
    failed_job = await session.get(Job, job.id, populate_existing=True)
    refreshed_segment = await session.get(VideoSegment, segment.id, populate_existing=True)
    refreshed_task = await session.get(ProviderTask, task.id, populate_existing=True)
    assert failed_job is not None and failed_job.status == "FAILED"
    assert failed_job.error_code == ErrorCode.AIGC_LABEL_FAILED
    assert refreshed_segment is not None and refreshed_segment.status == "SUCCEEDED"
    assert refreshed_task is not None and refreshed_task.status == "SUCCEEDED"
    media = await session.get(MediaObject, refreshed_segment.media_object_id)
    assert media is not None and media.label_status == "FAILED"


@pytest.mark.asyncio
async def test_ffmpeg_uses_exec_template_and_handles_failure(monkeypatch) -> None:
    captured: list[tuple[str, ...]] = []

    class ExistingTemp:
        def __enter__(self):
            return str(Path.cwd() / "tests")

        def __exit__(self, *_args):
            return None

    async def successful_exec(*args, **kwargs):
        captured.append(args)
        return FakeProcess(
            0,
            stdout=(
                b'{"format":{"duration":"5.0"},'
                b'"streams":[{"width":1080,"height":1920,"codec_name":"h264"}]}'
            ),
        )

    monkeypatch.setattr("asyncio.create_subprocess_exec", successful_exec)
    monkeypatch.setattr(
        "tempfile.TemporaryDirectory",
        lambda **_kwargs: ExistingTemp(),
    )
    monkeypatch.setattr(Path, "write_text", lambda *_args, **_kwargs: 0)
    root = Path.cwd() / "tests"
    settings = get_settings().model_copy(update={"media_temp_dir": root})
    source = root / "source.mp4"
    output = root / "output.mp4"
    probe = await FFmpegService(settings).compose(
        [source],
        output_path=output,
        width=1080,
        height=1920,
    )
    assert probe.width == 1080 and probe.duration_sec == 5
    assert captured and captured[0][0] == settings.ffmpeg_bin
    assert "concat" in captured[0]
    assert all(" | " not in argument for argument in captured[0])

    async def failed_exec(*args, **kwargs):
        return FakeProcess(1, stderr=b"ffmpeg error")

    monkeypatch.setattr("asyncio.create_subprocess_exec", failed_exec)
    with pytest.raises(AppError):
        await FFmpegService(settings).compose(
            [source],
            output_path=output,
            width=1080,
            height=1920,
        )

    async def missing_exec(*_args, **_kwargs):
        raise FileNotFoundError

    monkeypatch.setattr("asyncio.create_subprocess_exec", missing_exec)
    with pytest.raises(AppError, match="FFmpeg 不可用"):
        await FFmpegService(settings).compose(
            [source],
            output_path=output,
            width=1080,
            height=1920,
        )


@pytest.mark.asyncio
async def test_compose_failure_preserves_segments_and_marks_video_failed(
    session,
    storage,
    monkeypatch,
) -> None:
    user, project, batch, segment, _job = await _seed_segment(session, storage)
    media = MediaObject(
        user_id=user.id,
        project_id=project.id,
        bucket=storage.bucket,
        storage_key="segment/source.mp4",
        mime_type="video/mp4",
        size_bytes=5,
        media_type="VIDEO_SEGMENT",
        status="READY",
        aigc_label_required=True,
        label_status="APPLIED",
        label_policy_version="policy-v1",
        label_applied_at=utc_now(),
    )
    storage.put(media.storage_key, b"video", "video/mp4")
    session.add(media)
    await session.flush()
    segment.media_object_id = media.id
    segment.status = "SUCCEEDED"
    episode_video = EpisodeVideo(
        user_id=user.id,
        project_id=project.id,
        episode_id=segment.episode_id,
        generation_batch_id=batch.id,
        status="COMPOSING",
    )
    session.add(episode_video)
    await session.flush()
    compose_job = Job(
        user_id=user.id,
        project_id=project.id,
        job_type="COMPOSE_EPISODE_VIDEO",
        status="PENDING",
        input_payload={
            "episode_video_id": str(episode_video.id),
            "segment_ids": [str(segment.id)],
            "resolution": "1080x1920",
            "frame_rate": 30,
        },
    )
    session.add(compose_job)
    await session.commit()

    class FailingFFmpeg:
        async def compose(self, *_args, **_kwargs):
            raise RuntimeError("ffmpeg failed")

    class ExistingTemp:
        def __enter__(self):
            return str(Path.cwd() / "tests")

        def __exit__(self, *_args):
            return None

    monkeypatch.setattr("tempfile.TemporaryDirectory", lambda **_kwargs: ExistingTemp())
    monkeypatch.setattr(Path, "write_bytes", lambda *_args, **_kwargs: None)
    service = JobService(session, get_settings())
    await service.mark_queued(compose_job)
    claimed = await service.claim_job(compose_job.id, "compose-worker")
    assert claimed is not None
    context = WorkerJobContext(
        job_id=claimed.id,
        worker_id="compose-worker",
        session=session,
        service=service,
    )
    handler = ComposeEpisodeVideoHandler(
        get_settings().model_copy(update={"media_temp_dir": Path.cwd() / "tests"}),
        ffmpeg=FailingFFmpeg(),
        storage_factory=lambda: storage,
    )
    with pytest.raises(RuntimeError):
        await handler.execute(claimed, context)
    video_after = await session.get(EpisodeVideo, episode_video.id, populate_existing=True)
    segment_after = await session.get(VideoSegment, segment.id, populate_existing=True)
    assert video_after is not None and video_after.status == "FAILED"
    assert segment_after is not None
    assert segment_after.status == "SUCCEEDED"
    assert segment_after.media_object_id == media.id


@pytest.mark.asyncio
async def test_media_reference_service_protects_referenced_object(session, storage) -> None:
    user = User(phone=f"{uuid.uuid4()}@example.com", password_hash="x")
    session.add(user)
    await session.flush()
    project = Project(user_id=user.id, name="媒体")
    session.add(project)
    await session.flush()
    referenced = MediaObject(
        user_id=user.id,
        project_id=project.id,
        bucket=storage.bucket,
        storage_key="media/referenced.txt",
        mime_type="text/plain",
        size_bytes=3,
        media_type="NOVEL",
        status="DELETE_PENDING",
        aigc_label_required=False,
        deleted_at=utc_now() - timedelta(seconds=1),
    )
    unreferenced = MediaObject(
        user_id=user.id,
        project_id=project.id,
        bucket=storage.bucket,
        storage_key="media/orphan.txt",
        mime_type="text/plain",
        size_bytes=3,
        media_type="NOVEL",
        status="DELETE_PENDING",
        aigc_label_required=False,
        deleted_at=utc_now() - timedelta(seconds=1),
    )
    session.add_all([referenced, unreferenced])
    await session.flush()
    storage.put(referenced.storage_key, b"ref", "text/plain")
    storage.put(unreferenced.storage_key, b"old", "text/plain")
    session.add(
        Novel(
            project_id=project.id,
            media_object_id=referenced.id,
            title="小说",
            original_filename="novel.txt",
        )
    )
    await session.commit()
    result = await MediaReferenceService(session, storage).purge_delete_pending()
    assert result == {"deleted": 1, "protected": 1}
    referenced_after = await session.get(MediaObject, referenced.id, populate_existing=True)
    unreferenced_after = await session.get(MediaObject, unreferenced.id, populate_existing=True)
    assert referenced_after.status == "DELETE_PENDING"
    assert referenced.storage_key in storage.objects
    assert unreferenced_after.status == "DELETED"
    assert unreferenced.storage_key not in storage.objects

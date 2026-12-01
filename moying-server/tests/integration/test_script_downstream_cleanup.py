"""Re-splitting archives only derived data from the affected script episodes."""

from __future__ import annotations

import hashlib
import uuid

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.constants import MediaObjectStatus
from app.db.models.asset import Asset, AssetVersion, ShotAssetRelation
from app.db.models.deletion import DeletionBatch
from app.db.models.episode import Episode, EpisodeVersion
from app.db.models.job import Job
from app.db.models.media import MediaObject
from app.db.models.project import Project
from app.db.models.script import Script
from app.db.models.shot import Shot, ShotVersion
from app.db.models.user import User
from app.db.models.video import EpisodeVideo, VideoGenerationBatch, VideoSegment
from app.modules.replacements.service import ReplacementHistoryService
from app.modules.scripts.downstream import active_downstream_jobs


@pytest.mark.asyncio
async def test_archive_episode_downstream_soft_deletes_derived_script_data(session) -> None:
    user = User(
        id=uuid.uuid4(),
        phone="resplit@example.com",
        password_hash="x",
    )
    session.add(user)
    await session.flush()
    project = Project(user_id=user.id, name="Resplit", status="ACTIVE")
    session.add(project)
    await session.flush()
    script = Script(
        project_id=project.id,
        title="Resplit script",
        current_version=1,
        episode_count=1,
        content_markdown="# Episode",
        content_json={},
        content_hash=hashlib.sha256(b"script").hexdigest(),
        status="READY",
    )
    session.add(script)
    await session.flush()
    episode = Episode(
        project_id=project.id,
        script_id=script.id,
        episode_no=1,
        title="Episode 1",
        current_version=1,
        target_duration_sec=90,
    )
    session.add(episode)
    await session.flush()
    episode_version = EpisodeVersion(
        episode_id=episode.id,
        version_no=1,
        content_markdown="# Episode",
        content_json={},
        content_hash=hashlib.sha256(b"episode").hexdigest(),
        target_duration_sec=90,
    )
    session.add(episode_version)
    await session.flush()

    asset_media = MediaObject(
        user_id=user.id,
        project_id=project.id,
        bucket="moying",
        storage_key="asset.png",
        mime_type="image/png",
        size_bytes=1,
        media_type="ASSET",
        status="READY",
    )
    segment_media = MediaObject(
        user_id=user.id,
        project_id=project.id,
        bucket="moying",
        storage_key="segment.mp4",
        mime_type="video/mp4",
        size_bytes=1,
        media_type="VIDEO_SEGMENT",
        status="READY",
    )
    episode_media = MediaObject(
        user_id=user.id,
        project_id=project.id,
        bucket="moying",
        storage_key="episode.mp4",
        mime_type="video/mp4",
        size_bytes=1,
        media_type="EPISODE_VIDEO",
        status="READY",
    )
    session.add_all([asset_media, segment_media, episode_media])
    await session.flush()

    shot = Shot(
        project_id=project.id,
        episode_id=episode.id,
        shot_no=1,
        title="Shot 1",
        status="READY",
        current_version=1,
    )
    asset = Asset(
        user_id=user.id,
        project_id=project.id,
        source_script_id=script.id,
        asset_type="CHARACTER",
        name="Alice",
        status="ACTIVE",
        current_version=1,
    )
    session.add_all([shot, asset])
    await session.flush()
    shot_version = ShotVersion(
        shot_id=shot.id,
        version_no=1,
        scene_description="Scene",
        image_prompt="image prompt",
        video_prompt="video prompt",
        duration_sec=5,
        review_status="APPROVED",
        source_episode_version_id=episode_version.id,
        content_hash=hashlib.sha256(b"shot").hexdigest(),
    )
    asset_version = AssetVersion(
        asset_id=asset.id,
        version_no=1,
        prompt="asset prompt",
        media_object_id=asset_media.id,
        metadata_={},
    )
    session.add_all([shot_version, asset_version])
    await session.flush()
    session.add(
        ShotAssetRelation(
            shot_id=shot.id,
            shot_version_id=shot_version.id,
            asset_id=asset.id,
            asset_version_id=asset_version.id,
            relation_type="CHARACTER",
        )
    )
    batch = VideoGenerationBatch(
        user_id=user.id,
        project_id=project.id,
        episode_id=episode.id,
        source_episode_version_id=episode_version.id,
        status="COMPLETED",
        input_snapshot={},
    )
    session.add(batch)
    await session.flush()
    session.add_all(
        [
            VideoSegment(
                generation_batch_id=batch.id,
                project_id=project.id,
                episode_id=episode.id,
                shot_id=shot.id,
                shot_version_id=shot_version.id,
                segment_no=1,
                media_object_id=segment_media.id,
                status="SUCCEEDED",
                duration_sec=5,
                aspect_ratio="9:16",
                input_snapshot={},
            ),
            EpisodeVideo(
                user_id=user.id,
                project_id=project.id,
                episode_id=episode.id,
                generation_batch_id=batch.id,
                media_object_id=episode_media.id,
                status="READY",
            ),
        ]
    )
    await session.flush()

    session.add_all(
        [
            Job(
                user_id=user.id,
                project_id=project.id,
                job_type="STORYBOARD_SPLIT",
                status="RUNNING",
                input_payload={"episode_id": str(episode.id)},
            ),
            Job(
                user_id=user.id,
                project_id=project.id,
                job_type="IMAGE_GENERATION",
                status="QUEUED",
                input_payload={"asset_id": str(asset.id)},
            ),
            Job(
                user_id=user.id,
                project_id=project.id,
                job_type="VIDEO_GENERATION_BATCH",
                status="RUNNING",
                input_payload={"batch_id": str(batch.id)},
            ),
        ]
    )
    await session.flush()
    active_jobs = await active_downstream_jobs(
        session,
        user_id=user.id,
        episode_ids=[episode.id],
    )
    assert len(active_jobs) == 3

    result = await ReplacementHistoryService(
        session,
        get_settings(),
    ).archive_episode_downstream(
        user_id=user.id,
        episode_ids=[episode.id],
        source_job_id=None,
        kind="RESET_STORYBOARD",
        root_resource_id=episode.id,
    )

    assert result == {
        "replacement_batch_id": result["replacement_batch_id"],
        "shots": 1,
        "assets": 1,
        "video_generation_batches": 1,
        "video_segments": 1,
        "episode_videos": 1,
    }
    replacement_batch_id = uuid.UUID(str(result["replacement_batch_id"]))
    history = await session.get(DeletionBatch, replacement_batch_id)
    assert history is not None
    assert history.status == "SUPERSEDED"
    assert history.reason == "SYSTEM_REPLACEMENT"
    assert history.episode_id == episode.id
    for model, resource in (
        (Shot, shot),
        (Asset, asset),
        (VideoSegment, None),
        (EpisodeVideo, None),
    ):
        if resource is None:
            continue
        row = await session.get(model, resource.id, populate_existing=True)
        assert row is not None
        assert row.deleted_at is not None
        assert row.deletion_batch_id == replacement_batch_id
    assert await session.get(ShotVersion, shot_version.id, populate_existing=True) is not None
    assert (
        await session.scalar(select(ShotAssetRelation).where(ShotAssetRelation.shot_id == shot.id))
        is not None
    )
    assert await session.get(AssetVersion, asset_version.id, populate_existing=True) is not None
    refreshed_batch = await session.get(
        VideoGenerationBatch,
        batch.id,
        populate_existing=True,
    )
    assert refreshed_batch is not None
    assert refreshed_batch.deleted_at is not None
    assert refreshed_batch.deletion_batch_id == replacement_batch_id
    segment = await session.scalar(
        select(VideoSegment).where(VideoSegment.generation_batch_id == batch.id)
    )
    episode_video = await session.scalar(
        select(EpisodeVideo).where(EpisodeVideo.generation_batch_id == batch.id)
    )
    assert segment is not None and segment.deleted_at is not None
    assert episode_video is not None and episode_video.deleted_at is not None
    for media in (asset_media, segment_media, episode_media):
        refreshed = await session.get(MediaObject, media.id, populate_existing=True)
        assert refreshed is not None
        assert refreshed.status == MediaObjectStatus.READY.value

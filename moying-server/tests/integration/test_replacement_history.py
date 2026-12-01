"""Replacement history restore and retention cleanup."""

from __future__ import annotations

import hashlib
import uuid
from datetime import timedelta

import pytest

from app.core.config import get_settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import ConflictError
from app.db.models.asset import Asset, AssetVersion, ShotAssetRelation
from app.db.models.deletion import DeletionBatch
from app.db.models.episode import Episode, EpisodeVersion
from app.db.models.job import Job
from app.db.models.project import Project
from app.db.models.script import Script
from app.db.models.shot import Shot, ShotVersion
from app.db.models.user import User
from app.modules.episodes.schemas import SaveEpisodeRequest
from app.modules.episodes.service import EpisodeService
from app.modules.replacements.service import ReplacementHistoryService
from app.utils.datetime import utc_now
from tests.conftest import register_and_login
from tests.integration.test_stage5_deletions import _seed_tree


@pytest.mark.asyncio
async def test_replacement_history_restore_archives_current_version(
    client,
    session,
) -> None:
    login = await register_and_login(client, "replacement-history@example.com")
    user, project, _script, episode, old_shot, _asset = await _seed_tree(
        session,
        "replacement-history@example.com",
    )
    session.add(
        EpisodeVersion(
            episode_id=episode.id,
            version_no=1,
            content_markdown="# Episode",
            content_json={},
            content_hash=hashlib.sha256(b"episode").hexdigest(),
            target_duration_sec=90,
        )
    )
    await session.commit()
    service = ReplacementHistoryService(session, get_settings())
    archived = await service.archive_episode_downstream(
        user_id=user.id,
        episode_ids=[episode.id],
        source_job_id=None,
        kind="RESET_STORYBOARD",
        root_resource_id=episode.id,
    )
    await session.commit()
    batch_id = uuid.UUID(str(archived["replacement_batch_id"]))
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    history = await client.get(
        f"/api/v1/projects/{project.id}/replacement-history",
        params={"episode_id": str(episode.id)},
        headers=headers,
    )
    assert history.status_code == 200, history.text
    item = history.json()["data"]["items"][0]
    assert item["batch_id"] == str(batch_id)
    assert item["kind"] == "RESET_STORYBOARD"
    assert item["restorable"] is True
    assert item["item_counts"]["shot"] == 1

    new_shot = Shot(
        project_id=project.id,
        episode_id=episode.id,
        shot_no=old_shot.shot_no,
        title="新版本镜头",
        status="READY",
        current_version=1,
    )
    session.add(new_shot)
    await session.commit()
    new_shot_id = new_shot.id

    restored = await client.post(
        f"/api/v1/replacement-history/{batch_id}/restore",
        headers={
            **headers,
            "Idempotency-Key": "replacement-history-restore",
        },
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["data"]["restored_batch_id"] == str(batch_id)
    archived_current_id = uuid.UUID(restored.json()["data"]["archived_current_batch_id"])

    await session.rollback()
    old_after = await session.get(Shot, old_shot.id, populate_existing=True)
    new_after = await session.get(Shot, new_shot_id, populate_existing=True)
    target_batch = await session.get(DeletionBatch, batch_id, populate_existing=True)
    current_batch = await session.get(
        DeletionBatch,
        archived_current_id,
        populate_existing=True,
    )
    assert old_after is not None and old_after.deleted_at is None
    assert new_after is not None and new_after.deleted_at is not None
    assert target_batch is not None and target_batch.status == "RESTORED"
    assert current_batch is not None and current_batch.status == "SUPERSEDED"


@pytest.mark.asyncio
async def test_expired_replacement_history_is_physically_purged(session) -> None:
    owner = User(phone="replacement-purge@example.com", password_hash="x")
    session.add(owner)
    await session.flush()
    project = Project(user_id=owner.id, name="Purge")
    session.add(project)
    await session.commit()

    episode = await _seed_episode(session, owner.id, project.id)
    shot = Shot(
        project_id=project.id,
        episode_id=episode.id,
        shot_no=1,
        title="待清理镜头",
        status="READY",
        current_version=1,
    )
    session.add(shot)
    await session.flush()
    shot_id = shot.id
    asset = Asset(
        user_id=owner.id,
        project_id=project.id,
        asset_type="SCENE",
        name="待清理资产",
        status="ACTIVE",
        current_version=1,
    )
    session.add(asset)
    await session.flush()
    asset_id = asset.id
    asset_version = AssetVersion(asset_id=asset.id, version_no=1, prompt="old")
    session.add(asset_version)
    await session.flush()
    session.add(
        ShotAssetRelation(
            shot_id=shot.id,
            shot_version_id=(await _shot_version(session, shot.id)),
            asset_id=asset.id,
            asset_version_id=asset_version.id,
            relation_type="SCENE",
        )
    )
    await session.commit()

    service = ReplacementHistoryService(session, get_settings())
    archived = await service.archive_episode_downstream(
        user_id=owner.id,
        episode_ids=[episode.id],
        source_job_id=None,
        kind="RESET_STORYBOARD",
        root_resource_id=episode.id,
    )
    batch_id = uuid.UUID(str(archived["replacement_batch_id"]))
    batch = await session.get(DeletionBatch, batch_id)
    assert batch is not None
    batch.purge_after = utc_now() - timedelta(seconds=1)
    await session.commit()

    purged = await service.purge_expired()
    await session.commit()
    assert purged["replacement_batches"] == 1
    assert await session.get(Shot, shot_id, populate_existing=True) is None
    assert await session.get(Asset, asset_id, populate_existing=True) is None
    assert await session.get(DeletionBatch, batch_id, populate_existing=True) is None


@pytest.mark.asyncio
async def test_episode_replacement_restore_recovers_episode_version_snapshot(
    session,
) -> None:
    owner = User(phone="episode-replacement@example.com", password_hash="x")
    session.add(owner)
    await session.flush()
    project = Project(user_id=owner.id, name="Episode replacement")
    session.add(project)
    await session.commit()
    episode = await _seed_episode(session, owner.id, project.id)
    shot = Shot(
        project_id=project.id,
        episode_id=episode.id,
        shot_no=1,
        title="旧分镜",
        status="READY",
        current_version=1,
    )
    session.add(shot)
    await session.commit()
    service = ReplacementHistoryService(session, get_settings())
    archived = await service.archive_episode_downstream(
        user_id=owner.id,
        episode_ids=[episode.id],
        source_job_id=None,
        kind="RESET_EPISODES",
        root_resource_id=episode.script_id,
    )
    batch_id = uuid.UUID(str(archived["replacement_batch_id"]))

    episode.title = "新分集标题"
    episode.current_version = 2
    episode.target_duration_sec = 30
    session.add(
        EpisodeVersion(
            episode_id=episode.id,
            version_no=2,
            content_markdown="# New episode",
            content_json={},
            content_hash=hashlib.sha256(b"new-episode").hexdigest(),
            target_duration_sec=30,
        )
    )
    await session.commit()

    restored = await service.restore(user_id=owner.id, batch_id=batch_id)
    await session.commit()
    assert restored.restored_batch_id == batch_id
    assert restored.archived_current_batch_id is not None
    episode_after = await session.get(Episode, episode.id, populate_existing=True)
    assert episode_after is not None
    assert episode_after.title == "Episode 1"
    assert episode_after.current_version == 1
    assert episode_after.target_duration_sec == 90


@pytest.mark.asyncio
async def test_replacement_history_can_be_deleted_manually(session) -> None:
    owner = User(phone="replacement-manual-delete@example.com", password_hash="x")
    session.add(owner)
    await session.flush()
    project = Project(user_id=owner.id, name="Manual delete")
    session.add(project)
    await session.commit()
    episode = await _seed_episode(session, owner.id, project.id)
    shot = Shot(
        project_id=project.id,
        episode_id=episode.id,
        shot_no=1,
        title="待删除历史分镜",
        status="READY",
        current_version=1,
    )
    session.add(shot)
    await session.commit()
    shot_id = shot.id
    service = ReplacementHistoryService(session, get_settings())
    archived = await service.archive_episode_downstream(
        user_id=owner.id,
        episode_ids=[episode.id],
        source_job_id=None,
        kind="RESET_STORYBOARD",
        root_resource_id=episode.id,
    )
    batch_id = uuid.UUID(str(archived["replacement_batch_id"]))

    deleted = await service.delete_history(user_id=owner.id, batch_id=batch_id)
    await session.commit()

    assert deleted.batch_id == batch_id
    assert await session.get(Shot, shot_id, populate_existing=True) is None
    assert await session.get(DeletionBatch, batch_id, populate_existing=True) is None


@pytest.mark.asyncio
async def test_deleting_split_history_cascades_storyboard_history(session) -> None:
    owner = User(phone="replacement-cascade@example.com", password_hash="x")
    session.add(owner)
    await session.flush()
    project = Project(user_id=owner.id, name="Cascade")
    session.add(project)
    await session.commit()
    episode = await _seed_episode(session, owner.id, project.id)
    shot = Shot(
        project_id=project.id,
        episode_id=episode.id,
        shot_no=1,
        title="级联分镜",
        status="READY",
        current_version=1,
    )
    session.add(shot)
    await session.commit()
    shot_id = shot.id
    service = ReplacementHistoryService(session, get_settings())
    storyboard = await service.archive_episode_downstream(
        user_id=owner.id,
        episode_ids=[episode.id],
        source_job_id=None,
        kind="RESET_STORYBOARD",
        root_resource_id=episode.id,
    )
    split = await service.archive_episode_downstream(
        user_id=owner.id,
        episode_ids=[episode.id],
        source_job_id=None,
        kind="RESET_EPISODES",
        root_resource_id=episode.script_id,
    )
    storyboard_batch_id = uuid.UUID(str(storyboard["replacement_batch_id"]))
    split_batch_id = uuid.UUID(str(split["replacement_batch_id"]))
    storyboard_batch = await session.get(DeletionBatch, storyboard_batch_id)
    assert storyboard_batch is not None
    assert storyboard_batch.parent_batch_id == split_batch_id

    deleted = await service.delete_history(user_id=owner.id, batch_id=split_batch_id)
    await session.commit()

    assert deleted.deleted_batch_count == 2
    assert await session.get(Shot, shot_id, populate_existing=True) is None
    assert await session.get(DeletionBatch, storyboard_batch_id, populate_existing=True) is None
    assert await session.get(DeletionBatch, split_batch_id, populate_existing=True) is None


@pytest.mark.asyncio
async def test_expired_split_history_cascades_unexpired_storyboard_history(session) -> None:
    owner = User(phone="replacement-auto-cascade@example.com", password_hash="x")
    session.add(owner)
    await session.flush()
    project = Project(user_id=owner.id, name="Auto cascade")
    session.add(project)
    await session.commit()
    episode = await _seed_episode(session, owner.id, project.id)
    shot = Shot(
        project_id=project.id,
        episode_id=episode.id,
        shot_no=1,
        title="自动级联分镜",
        status="READY",
        current_version=1,
    )
    session.add(shot)
    await session.commit()
    service = ReplacementHistoryService(session, get_settings())
    storyboard = await service.archive_episode_downstream(
        user_id=owner.id,
        episode_ids=[episode.id],
        source_job_id=None,
        kind="RESET_STORYBOARD",
        root_resource_id=episode.id,
    )
    split = await service.archive_episode_downstream(
        user_id=owner.id,
        episode_ids=[episode.id],
        source_job_id=None,
        kind="RESET_EPISODES",
        root_resource_id=episode.script_id,
    )
    storyboard_batch_id = uuid.UUID(str(storyboard["replacement_batch_id"]))
    split_batch_id = uuid.UUID(str(split["replacement_batch_id"]))
    split_batch = await session.get(DeletionBatch, split_batch_id)
    storyboard_batch = await session.get(DeletionBatch, storyboard_batch_id)
    assert split_batch is not None and storyboard_batch is not None
    split_batch.purge_after = utc_now() - timedelta(seconds=1)
    storyboard_batch.purge_after = utc_now() + timedelta(days=3)
    await session.commit()

    purged = await service.purge_expired()
    await session.commit()

    assert purged["replacement_batches"] == 2
    assert await session.get(DeletionBatch, storyboard_batch_id) is None
    assert await session.get(DeletionBatch, split_batch_id) is None


@pytest.mark.asyncio
async def test_storyboard_restore_requires_matching_episode_version(session) -> None:
    owner = User(phone="replacement-version-guard@example.com", password_hash="x")
    session.add(owner)
    await session.flush()
    project = Project(user_id=owner.id, name="Version guard")
    session.add(project)
    await session.commit()
    episode = await _seed_episode(session, owner.id, project.id)
    shot = Shot(
        project_id=project.id,
        episode_id=episode.id,
        shot_no=1,
        title="旧版本分镜",
        status="READY",
        current_version=1,
    )
    session.add(shot)
    await session.commit()
    service = ReplacementHistoryService(session, get_settings())
    archived = await service.archive_episode_downstream(
        user_id=owner.id,
        episode_ids=[episode.id],
        source_job_id=None,
        kind="RESET_STORYBOARD",
        root_resource_id=episode.id,
    )
    batch_id = uuid.UUID(str(archived["replacement_batch_id"]))
    episode.current_version = 2
    session.add(
        EpisodeVersion(
            episode_id=episode.id,
            version_no=2,
            content_markdown="# New",
            content_json={},
            content_hash=hashlib.sha256(b"new").hexdigest(),
            target_duration_sec=90,
        )
    )
    await session.commit()

    with pytest.raises(ConflictError) as error:
        await service.restore(user_id=owner.id, batch_id=batch_id)

    assert error.value.error_code == ErrorCode.REPLACEMENT_VERSION_CONFLICT
    assert error.value.message == "请先恢复原剧集版本！"


@pytest.mark.asyncio
async def test_save_after_history_restore_uses_next_available_version(session) -> None:
    owner = User(phone="episode-restored-save@example.com", password_hash="x")
    session.add(owner)
    await session.flush()
    project = Project(user_id=owner.id, name="Restored save")
    session.add(project)
    await session.commit()
    episode = await _seed_episode(session, owner.id, project.id)
    for version_no in range(2, 7):
        session.add(
            EpisodeVersion(
                episode_id=episode.id,
                version_no=version_no,
                content_markdown=f"# Version {version_no}",
                content_json={},
                content_hash=hashlib.sha256(f"version-{version_no}".encode()).hexdigest(),
                target_duration_sec=60,
            )
        )
    episode.current_version = 5
    await session.commit()

    result = await EpisodeService(session, get_settings()).save(
        episode_id=episode.id,
        user_id=owner.id,
        payload=SaveEpisodeRequest(
            content_markdown="# Edited after restore",
            target_duration_sec=45,
            base_version=5,
        ),
    )

    assert result.current_version == 7
    assert result.content_markdown == "# Edited after restore"


@pytest.mark.asyncio
async def test_restore_only_blocks_active_jobs_in_the_current_project(session) -> None:
    owner = User(phone="replacement-project-jobs@example.com", password_hash="x")
    session.add(owner)
    await session.flush()
    project = Project(user_id=owner.id, name="Current project")
    other_project = Project(user_id=owner.id, name="Other project")
    session.add_all([project, other_project])
    await session.commit()
    episode = await _seed_episode(session, owner.id, project.id)
    shot = Shot(
        project_id=project.id,
        episode_id=episode.id,
        shot_no=1,
        title="活动任务分镜",
        status="READY",
        current_version=1,
    )
    session.add(shot)
    await session.commit()
    service = ReplacementHistoryService(session, get_settings())
    archived = await service.archive_episode_downstream(
        user_id=owner.id,
        episode_ids=[episode.id],
        source_job_id=None,
        kind="RESET_STORYBOARD",
        root_resource_id=episode.id,
    )
    batch_id = uuid.UUID(str(archived["replacement_batch_id"]))
    current_job = Job(
        user_id=owner.id,
        project_id=project.id,
        job_type="STORYBOARD_SPLIT",
        status="RUNNING",
        input_payload={"episode_id": str(episode.id)},
    )
    session.add(current_job)
    await session.commit()

    with pytest.raises(ConflictError) as error:
        await service.restore(user_id=owner.id, batch_id=batch_id)
    assert error.value.error_code == ErrorCode.REPLACEMENT_JOB_ACTIVE

    current_job.status = "SUCCEEDED"
    session.add(
        Job(
            user_id=owner.id,
            project_id=other_project.id,
            job_type="SCRIPT_SPLIT_EPISODES",
            status="RUNNING",
            input_payload={},
        )
    )
    await session.commit()

    restored = await service.restore(user_id=owner.id, batch_id=batch_id)
    await session.commit()
    assert restored.restored_batch_id == batch_id


async def _seed_episode(session, user_id, project_id):
    script = Script(
        project_id=project_id,
        title="Replacement script",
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
        project_id=project_id,
        script_id=script.id,
        episode_no=1,
        title="Episode 1",
        current_version=1,
        target_duration_sec=90,
    )
    session.add(episode)
    await session.flush()
    session.add(
        EpisodeVersion(
            episode_id=episode.id,
            version_no=1,
            content_markdown="# Episode",
            content_json={},
            content_hash=hashlib.sha256(b"episode").hexdigest(),
            target_duration_sec=90,
        )
    )
    await session.commit()
    return episode


async def _shot_version(session, shot_id) -> uuid.UUID:
    version = ShotVersion(
        shot_id=shot_id,
        version_no=1,
        scene_description="Scene",
        duration_sec=5,
        review_status="APPROVED",
        content_hash=hashlib.sha256(b"shot").hexdigest(),
    )
    session.add(version)
    await session.flush()
    return version.id

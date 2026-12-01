"""第五阶段统一删除、PENDING 续办、恢复与冲突测试。"""

from __future__ import annotations

import hashlib
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models.asset import Asset, AssetVersion, ShotAssetRelation
from app.db.models.deletion import DeletionBatch
from app.db.models.episode import Episode
from app.db.models.job import Job
from app.db.models.media import MediaObject
from app.db.models.project import Project
from app.db.models.script import Script
from app.db.models.shot import Shot, ShotVersion
from app.db.models.user import User
from app.modules.deletions.service import ResourceDeletionService
from app.modules.jobs.service import JobService
from app.utils.datetime import utc_now
from tests.conftest import phone_for_account, register_and_login
from tests.integration.test_job_service import RecordingBus


async def _seed_tree(session, email: str):
    user = await session.scalar(select(User).where(User.phone == phone_for_account(email)))
    assert user is not None
    project = Project(user_id=user.id, name="删除项目")
    session.add(project)
    await session.flush()
    script = Script(
        project_id=project.id,
        title="删除剧本",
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
        target_duration_sec=30,
    )
    session.add(episode)
    await session.flush()
    shot = Shot(
        project_id=project.id,
        episode_id=episode.id,
        shot_no=1,
        title="镜头",
        current_version=1,
    )
    asset = Asset(
        user_id=user.id,
        project_id=project.id,
        source_script_id=script.id,
        asset_type="CHARACTER",
        name="角色",
        current_version=1,
    )
    session.add_all([shot, asset])
    await session.flush()
    shot_version = ShotVersion(
        shot_id=shot.id,
        version_no=1,
        scene_description="场景",
        duration_sec=5,
        review_status="APPROVED",
        content_hash=hashlib.sha256(b"v").hexdigest(),
    )
    asset_version = AssetVersion(asset_id=asset.id, version_no=1, prompt="角色图")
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
    await session.commit()
    return user, project, script, episode, shot, asset


@pytest.mark.asyncio
async def test_batch_delete_project_pending_then_maintenance_completes(
    client,
    session,
) -> None:
    login = await register_and_login(client, "stage5-delete@example.com")
    user, project, script, episode, shot, asset = await _seed_tree(
        session,
        "stage5-delete@example.com",
    )
    job = Job(
        user_id=user.id,
        project_id=project.id,
        job_type="stage5-delete-job",
        status="PENDING",
        input_payload={},
    )
    session.add(job)
    await session.commit()
    missing = uuid.uuid4()
    response = await client.post(
        "/api/v1/resources/batch-delete",
        headers={
            "Authorization": f"Bearer {login['access_token']}",
            "Idempotency-Key": "stage5-delete-batch",
        },
        json={
            "items": [
                {"resource_type": "PROJECT", "resource_id": str(project.id)},
                {"resource_type": "SHOT", "resource_id": str(missing)},
            ]
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    root = next(
        item
        for item in data["items"]
        if item["resource_type"] == "PROJECT" and item["resource_id"] == str(project.id)
    )
    assert root["status"] == "PENDING"
    assert root["cascade"] is False
    assert data["summary"]["pending_count"] >= 1
    assert data["summary"]["rejected_count"] == 1
    cancelled = await session.get(Job, job.id, populate_existing=True)
    assert cancelled is not None and cancelled.status == "CANCELLING"
    await JobService(session, get_settings(), RecordingBus()).confirm_cancelled(
        job.id,
        None,
    )
    resumed = await ResourceDeletionService(
        session,
        get_settings(),
    ).resume_pending()
    assert resumed["completed"] >= 1
    for model, resource in (
        (Project, project),
        (Script, script),
        (Episode, episode),
        (Shot, shot),
        (Asset, asset),
    ):
        row = await session.get(model, resource.id, populate_existing=True)
        assert row is not None
        assert row.deleted_at is not None
    deletion = await session.scalar(
        select(DeletionBatch).where(
            DeletionBatch.resource_type == "PROJECT",
            DeletionBatch.resource_id == project.id,
        )
    )
    assert deletion is not None and deletion.status == "DELETED"


@pytest.mark.asyncio
async def test_asset_reference_confirmation_and_restore(client, session) -> None:
    login = await register_and_login(client, "stage5-asset@example.com")
    _user, _project, _script, _episode, _shot, asset = await _seed_tree(
        session,
        "stage5-asset@example.com",
    )
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    rejected = await client.post(
        "/api/v1/resources/batch-delete",
        headers={**headers, "Idempotency-Key": "stage5-asset-reject"},
        json={"items": [{"resource_type": "ASSET", "resource_id": str(asset.id)}]},
    )
    assert rejected.status_code == 200, rejected.text
    item = rejected.json()["data"]["items"][0]
    assert item["status"] == "REJECTED"
    assert item["error_code"] == "ASSET_IN_USE"

    deleted = await client.post(
        "/api/v1/resources/batch-delete",
        headers={**headers, "Idempotency-Key": "stage5-asset-confirm"},
        json={
            "items": [
                {
                    "resource_type": "ASSET",
                    "resource_id": str(asset.id),
                    "confirm_preserve_references": True,
                }
            ]
        },
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["items"][0]["status"] == "DELETED"
    restored = await client.post(
        f"/api/v1/assets/{asset.id}/restore",
        headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["data"]["status"] == "RESTORED"


@pytest.mark.asyncio
async def test_restore_conflict_and_project_cascade_restore(client, session) -> None:
    login = await register_and_login(client, "stage5-restore@example.com")
    _user, project, _script, episode, shot, _asset = await _seed_tree(
        session,
        "stage5-restore@example.com",
    )
    shot_id = shot.id
    shot_no = shot.shot_no
    project_id = project.id
    episode_id = episode.id
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    deleted = await client.delete(f"/api/v1/shots/{shot_id}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    await session.rollback()
    deleted_shot = await session.get(Shot, shot_id, populate_existing=True)
    assert deleted_shot is not None and deleted_shot.deleted_at is not None
    replacement = Shot(
        project_id=project_id,
        episode_id=episode_id,
        shot_no=shot_no,
        title="替代镜头",
        current_version=1,
    )
    session.add(replacement)
    await session.commit()
    conflict = await client.post(f"/api/v1/shots/{shot_id}/restore", headers=headers)
    assert conflict.status_code == 409
    assert conflict.json()["data"]["error_code"] == "RESTORE_CONFLICT"

    project_deleted = await client.delete(
        f"/api/v1/projects/{project_id}",
        headers=headers,
    )
    assert project_deleted.status_code == 200
    assert project_deleted.json()["data"]["status"] == "DELETED"
    project_restored = await client.post(
        f"/api/v1/projects/{project_id}/restore",
        headers=headers,
    )
    assert project_restored.status_code == 200, project_restored.text
    episode_row = await session.get(Episode, episode_id, populate_existing=True)
    assert episode_row is not None and episode_row.deleted_at is None


@pytest.mark.asyncio
async def test_recycle_bin_lists_details_and_batch_restores(client, session) -> None:
    login = await register_and_login(client, "stage5-recycle@example.com")
    _user, project, _script, _episode, _shot, _asset = await _seed_tree(
        session,
        "stage5-recycle@example.com",
    )
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    deleted = await client.post(
        "/api/v1/resources/batch-delete",
        headers={**headers, "Idempotency-Key": "stage5-recycle-delete"},
        json={"items": [{"resource_type": "PROJECT", "resource_id": str(project.id)}]},
    )
    assert deleted.status_code == 200, deleted.text
    deletion = deleted.json()["data"]["items"][0]
    assert deletion["status"] == "DELETED"

    recycle = await client.get("/api/v1/resources/recycle-bin", headers=headers)
    assert recycle.status_code == 200, recycle.text
    page = recycle.json()["data"]
    assert page["total"] == 1
    item = page["items"][0]
    assert item["root_resource_type"] == "PROJECT"
    assert item["root_name"] == "删除项目"
    assert item["item_counts"]["project"] == 1
    assert item["restorable"] is True
    assert item["status"] == "RECOVERABLE"

    searched = await client.get(
        "/api/v1/resources/recycle-bin?keyword=删除项目",
        headers=headers,
    )
    assert searched.status_code == 200
    assert searched.json()["data"]["total"] == 1

    detail = await client.get(
        f"/api/v1/resources/recycle-bin/{item['batch_id']}",
        headers=headers,
    )
    assert detail.status_code == 200, detail.text
    assert len(detail.json()["data"]["items"]) >= 2

    restored = await client.post(
        "/api/v1/resources/batch-restore",
        headers={**headers, "Idempotency-Key": "stage5-recycle-restore"},
        json={
            "items": [
                {
                    "resource_type": "PROJECT",
                    "resource_id": str(project.id),
                }
            ]
        },
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["data"]["summary"]["restored_count"] == 1
    await session.rollback()
    project_row = await session.get(Project, project.id, populate_existing=True)
    assert project_row is not None and project_row.deleted_at is None

    empty = await client.get("/api/v1/resources/recycle-bin", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["data"]["total"] == 0


@pytest.mark.asyncio
async def test_recycle_bin_blocks_expired_restore(client, session) -> None:
    login = await register_and_login(client, "stage5-recycle-expired@example.com")
    _user, project, _script, _episode, _shot, _asset = await _seed_tree(
        session,
        "stage5-recycle-expired@example.com",
    )
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    deleted = await client.post(
        "/api/v1/resources/batch-delete",
        headers={**headers, "Idempotency-Key": "stage5-expired-delete"},
        json={"items": [{"resource_type": "PROJECT", "resource_id": str(project.id)}]},
    )
    assert deleted.status_code == 200, deleted.text
    batch_id = deleted.json()["data"]["items"][0]["deletion_batch_id"]
    batch = await session.get(DeletionBatch, uuid.UUID(batch_id))
    assert batch is not None
    batch.purge_after = utc_now() - timedelta(seconds=1)
    project.purge_after = batch.purge_after
    await session.commit()

    recycle = await client.get(
        "/api/v1/resources/recycle-bin?status=EXPIRED",
        headers=headers,
    )
    assert recycle.status_code == 200, recycle.text
    item = recycle.json()["data"]["items"][0]
    assert item["status"] == "EXPIRED"
    assert item["restorable"] is False
    assert "保留期" in item["blocked_reason"]

    restore = await client.post(
        "/api/v1/resources/batch-restore",
        headers={**headers, "Idempotency-Key": "stage5-expired-restore"},
        json={
            "items": [
                {
                    "resource_type": "PROJECT",
                    "resource_id": str(project.id),
                }
            ]
        },
    )
    assert restore.status_code == 200, restore.text
    assert restore.json()["data"]["summary"]["rejected_count"] == 1


@pytest.mark.asyncio
async def test_permanently_delete_recycle_bin_project_removes_tree_and_media(
    client,
    session,
    storage,
) -> None:
    login = await register_and_login(client, "stage5-permanent@example.com")
    user, project, script, episode, shot, asset = await _seed_tree(
        session,
        "stage5-permanent@example.com",
    )
    media = MediaObject(
        user_id=user.id,
        project_id=project.id,
        bucket=storage.bucket,
        storage_key="permanent/asset.png",
        mime_type="image/png",
        size_bytes=4,
        media_type="IMAGE",
        status="READY",
    )
    session.add(media)
    await session.flush()
    asset_version = await session.scalar(
        select(AssetVersion).where(AssetVersion.asset_id == asset.id)
    )
    assert asset_version is not None
    asset_version.media_object_id = media.id
    session.add(
        Job(
            user_id=user.id,
            project_id=project.id,
            job_type="permanent-delete",
            status="SUCCEEDED",
            input_payload={},
        )
    )
    storage.put(media.storage_key, b"data", "image/png")
    await session.commit()
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    deleted = await client.post(
        "/api/v1/resources/batch-delete",
        headers={**headers, "Idempotency-Key": "stage5-permanent-soft"},
        json={"items": [{"resource_type": "PROJECT", "resource_id": str(project.id)}]},
    )
    assert deleted.status_code == 200, deleted.text
    batch_id = deleted.json()["data"]["items"][0]["deletion_batch_id"]
    batch_uuid = uuid.UUID(batch_id)

    permanent = await client.delete(
        f"/api/v1/resources/recycle-bin/{batch_id}",
        headers=headers,
    )
    assert permanent.status_code == 200, permanent.text
    assert permanent.json()["data"]["status"] == "DELETED"
    assert permanent.json()["data"]["media_deleted"] == 1

    await session.rollback()
    for model, resource in (
        (Project, project),
        (Script, script),
        (Episode, episode),
        (Shot, shot),
        (Asset, asset),
        (MediaObject, media),
    ):
        assert await session.get(model, resource.id, populate_existing=True) is None
    assert await session.get(DeletionBatch, batch_uuid, populate_existing=True) is None
    assert storage.objects == {}

    recycle = await client.get("/api/v1/resources/recycle-bin", headers=headers)
    assert recycle.status_code == 200
    assert recycle.json()["data"]["total"] == 0


@pytest.mark.asyncio
async def test_batch_permanently_delete_recycle_bin_items(client, session) -> None:
    login = await register_and_login(client, "stage5-permanent-batch@example.com")
    user = await session.scalar(
        select(User).where(User.phone == phone_for_account("stage5-permanent-batch@example.com"))
    )
    assert user is not None
    projects = [Project(user_id=user.id, name=f"永久删除项目 {index}") for index in range(2)]
    session.add_all(projects)
    await session.commit()
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    deleted = await client.post(
        "/api/v1/resources/batch-delete",
        headers={**headers, "Idempotency-Key": "stage5-permanent-batch-soft"},
        json={
            "items": [
                {"resource_type": "PROJECT", "resource_id": str(project.id)} for project in projects
            ]
        },
    )
    assert deleted.status_code == 200, deleted.text
    batch_ids = [
        item["deletion_batch_id"]
        for item in deleted.json()["data"]["items"]
        if item["resource_type"] == "PROJECT"
    ]
    assert len(batch_ids) == 2

    permanent = await client.post(
        "/api/v1/resources/recycle-bin/batch-delete",
        headers={**headers, "Idempotency-Key": "stage5-permanent-batch"},
        json={"batch_ids": batch_ids},
    )
    assert permanent.status_code == 200, permanent.text
    assert permanent.json()["data"]["summary"] == {
        "total_count": 2,
        "deleted_count": 2,
        "rejected_count": 0,
    }
    await session.rollback()
    for project in projects:
        assert await session.get(Project, project.id, populate_existing=True) is None


@pytest.mark.asyncio
async def test_permanently_delete_script_preserves_project_and_detaches_assets(
    client,
    session,
) -> None:
    login = await register_and_login(client, "stage5-permanent-script@example.com")
    _user, project, script, episode, shot, asset = await _seed_tree(
        session,
        "stage5-permanent-script@example.com",
    )
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    deleted = await client.delete(f"/api/v1/scripts/{script.id}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    batch_id = deleted.json()["data"]["deletion_batch_id"]

    permanent = await client.delete(
        f"/api/v1/resources/recycle-bin/{batch_id}",
        headers=headers,
    )
    assert permanent.status_code == 200, permanent.text
    assert permanent.json()["data"]["status"] == "DELETED"

    await session.rollback()
    assert await session.get(Project, project.id, populate_existing=True) is not None
    asset_after = await session.get(Asset, asset.id, populate_existing=True)
    assert asset_after is not None
    assert asset_after.source_script_id is None
    for model, resource in (
        (Script, script),
        (Episode, episode),
        (Shot, shot),
    ):
        assert await session.get(model, resource.id, populate_existing=True) is None

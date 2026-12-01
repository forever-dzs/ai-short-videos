"""Asset image deletion keeps the logical asset available for regeneration."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.db.models.asset import Asset, AssetVersion, ShotAssetRelation
from app.db.models.media import MediaObject
from tests.conftest import create_ready_model_config, register_and_login
from tests.integration.test_stage5_deletions import _seed_tree


@pytest.mark.asyncio
async def test_delete_asset_image_unbinds_image_and_keeps_regeneration_target(
    client,
    session,
    storage,
) -> None:
    login = await register_and_login(client, "asset-image-delete@example.com")
    user, _project, _script, _episode, shot, asset = await _seed_tree(
        session,
        "asset-image-delete@example.com",
    )
    media = MediaObject(
        user_id=user.id,
        project_id=asset.project_id,
        bucket=storage.bucket,
        storage_key="asset-image/current.png",
        original_filename="current.png",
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
    session.add(media)
    await session.flush()
    first_version = await session.scalar(
        select(AssetVersion).where(
            AssetVersion.asset_id == asset.id,
            AssetVersion.version_no == 1,
        )
    )
    assert first_version is not None
    first_version.media_object_id = media.id
    asset.current_version = 2
    session.add(
        AssetVersion(
            asset_id=asset.id,
            version_no=2,
            prompt="当前图",
            media_object_id=media.id,
        )
    )
    storage.put(media.storage_key, b"data", "image/png")
    await session.commit()
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    deleted = await client.delete(
        f"/api/v1/assets/{asset.id}/image",
        headers=headers,
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["status"] == "DELETED"
    assert storage.objects == {}

    await session.rollback()
    asset_after = await session.get(Asset, asset.id, populate_existing=True)
    assert asset_after is not None and asset_after.deleted_at is None
    versions = list(
        (
            await session.scalars(
                select(AssetVersion)
                .where(AssetVersion.asset_id == asset.id)
                .execution_options(populate_existing=True)
            )
        ).all()
    )
    assert versions and all(version.media_object_id is None for version in versions)
    relation = await session.scalar(
        select(ShotAssetRelation)
        .where(
            ShotAssetRelation.shot_id == shot.id,
            ShotAssetRelation.asset_id == asset.id,
        )
        .execution_options(populate_existing=True)
    )
    current = next(version for version in versions if version.version_no == 2)
    assert relation is not None
    assert relation.asset_version_id == current.id
    assert relation.prompt_reference_enabled is False

    detail = await client.get(f"/api/v1/shots/{shot.id}", headers=headers)
    assert detail.status_code == 200, detail.text
    asset_refs = detail.json()["data"]["shot"]["assets"]
    asset_ref = next(item for item in asset_refs if item["asset_id"] == str(asset.id))
    assert asset_ref["reference_status"] == "NO_IMAGE"

    model = await create_ready_model_config(
        client,
        headers,
        model_type="IMAGE",
        model_name="mock-image",
    )
    regenerated = await client.post(
        f"/api/v1/assets/{asset.id}/generate-image",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "model_config_id": model["id"],
            "prompt": "重新生成资产图",
            "force_new_version": False,
        },
    )
    assert regenerated.status_code == 202, regenerated.text


@pytest.mark.asyncio
async def test_batch_delete_asset_images_keeps_assets(client, session) -> None:
    login = await register_and_login(client, "asset-image-batch@example.com")
    user, project, script, _episode, _shot, first_asset = await _seed_tree(
        session,
        "asset-image-batch@example.com",
    )
    second_asset = Asset(
        user_id=user.id,
        project_id=project.id,
        source_script_id=script.id,
        asset_type="PROP",
        name="备选道具",
        current_version=1,
    )
    session.add(second_asset)
    await session.flush()
    session.add(
        AssetVersion(
            asset_id=second_asset.id,
            version_no=1,
            prompt="备选道具设定图",
        )
    )
    await session.commit()
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    deleted = await client.post(
        "/api/v1/assets/batch-delete-images",
        headers={**headers, "Idempotency-Key": "asset-image-batch-delete"},
        json={"asset_ids": [str(first_asset.id), str(second_asset.id)]},
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["summary"]["deleted_count"] == 2

    await session.rollback()
    assert await session.get(Asset, first_asset.id, populate_existing=True) is not None
    assert await session.get(Asset, second_asset.id, populate_existing=True) is not None

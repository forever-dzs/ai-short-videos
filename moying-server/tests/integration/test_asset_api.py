"""Asset CRUD、版本、导出和用户隔离。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from app.db.models.asset import Asset, AssetVersion
from app.db.models.media import MediaObject
from tests.conftest import register_and_login
from tests.integration.test_project_api import _create_project


@pytest.mark.asyncio
async def test_asset_create_versions_export_and_isolation(client, session) -> None:
    first = await register_and_login(client, "asset-a@example.com")
    token = first["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = await _create_project(client, token, "资产项目")
    created = await client.post(
        "/api/v1/assets",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "project_id": project["id"],
            "source_script_id": None,
            "asset_type": "CHARACTER",
            "name": "沈砚",
            "description": "主角",
            "prompt": "古风男性角色设定图",
            "metadata": {"hair": "black"},
        },
    )
    assert created.status_code == 201, created.text
    asset = created.json()["data"]
    assert asset["current_version"] == 1
    assert asset["reference_count"] == 0
    versions = await client.get(
        f"/api/v1/assets/{asset['id']}/versions",
        headers=headers,
    )
    assert versions.status_code == 200
    assert versions.json()["data"]["total"] == 1
    assert versions.json()["data"]["items"][0]["prompt"] == "古风男性角色设定图"
    without_image = await client.get(
        "/api/v1/assets?has_image=true",
        headers=headers,
    )
    assert without_image.json()["data"]["total"] == 0

    asset_row = await session.get(Asset, uuid.UUID(asset["id"]))
    assert asset_row is not None
    media = MediaObject(
        user_id=asset_row.user_id,
        project_id=asset_row.project_id,
        bucket="test-bucket",
        storage_key=f"{asset_row.user_id}/image/generated.png",
        original_filename="generated.png",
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
    asset_row.current_version = 2
    session.add(
        AssetVersion(
            asset_id=asset_row.id,
            version_no=2,
            prompt="已生成角色图",
            media_object_id=media.id,
            metadata_={"width": 1024, "height": 1024},
        )
    )
    await session.commit()

    refreshed = await client.get(f"/api/v1/assets/{asset['id']}", headers=headers)
    assert refreshed.status_code == 200
    assert refreshed.json()["data"]["thumbnail_url"].startswith("memory://")
    version_items = (
        await client.get(f"/api/v1/assets/{asset['id']}/versions", headers=headers)
    ).json()["data"]["items"]
    assert version_items[0]["thumbnail_url"].startswith("memory://")
    with_image = await client.get(
        "/api/v1/assets?has_image=true",
        headers=headers,
    )
    assert with_image.json()["data"]["total"] == 1

    updated = await client.put(
        f"/api/v1/assets/{asset['id']}",
        headers=headers,
        json={"description": "更新后的角色描述"},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["description"] == "更新后的角色描述"
    exported = await client.get("/api/v1/assets/export", headers=headers)
    assert exported.status_code == 200
    assert exported.content.startswith(b"\xef\xbb\xbf")
    assert "asset_id,asset_name" in exported.content.decode("utf-8-sig")

    client.cookies.clear()
    second = await register_and_login(client, "asset-b@example.com")
    denied = await client.get(
        f"/api/v1/assets/{asset['id']}",
        headers={"Authorization": f"Bearer {second['access_token']}"},
    )
    assert denied.status_code == 404

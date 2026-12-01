"""User-uploaded asset images use the presigned storage flow and stay referenceable."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.db.models.media import MediaObject
from tests.conftest import register_and_login
from tests.integration.test_project_api import _create_project
from tests.integration.test_stage5_deletions import _seed_tree

PNG_BYTES = b"\x89PNG\r\n\x1a\nuser-uploaded-asset"


@pytest.mark.asyncio
async def test_asset_image_upload_can_be_referenced_by_current_script(
    client,
    session,
    storage,
) -> None:
    login = await register_and_login(client, "asset-upload@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    _user, project, script, _episode, shot, _asset = await _seed_tree(
        session,
        "asset-upload@example.com",
    )

    init = await client.post(
        "/api/v1/assets/image-uploads",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "project_id": str(project.id),
            "source_script_id": str(script.id),
            "asset_type": "SCENE",
            "name": "用户上传雪景",
            "description": "用户上传资产图",
            "metadata": {"origin": "local"},
            "filename": "雪景.png",
            "content_type": "image/png",
            "size_bytes": len(PNG_BYTES),
        },
    )
    assert init.status_code == 201, init.text
    ticket = init.json()["data"]
    assert ticket["upload_method"] == "PUT"
    assert ticket["upload_headers"]["Content-Type"] == "image/png"
    assert storage.last_key

    storage.put(storage.last_key, PNG_BYTES, "image/png")
    complete = await client.post(
        f"/api/v1/assets/image-uploads/{ticket['asset_id']}/complete",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "media_object_id": ticket["media_object_id"],
            "size_bytes": len(PNG_BYTES),
            "content_type": "image/png",
        },
    )
    assert complete.status_code == 200, complete.text
    asset = complete.json()["data"]
    assert asset["project_id"] == str(project.id)
    assert asset["source_script_id"] == str(script.id)
    assert asset["description"] == "用户上传资产图"
    assert asset["thumbnail_url"].startswith("memory://")

    await session.rollback()
    media = await session.get(
        MediaObject,
        uuid.UUID(ticket["media_object_id"]),
        populate_existing=True,
    )
    assert media is not None
    assert media.status == "READY"
    assert media.aigc_label_required is False
    assert media.label_payload["reason"] == "USER_UPLOAD_ASSET_IMAGE"
    assert media.sha256

    listed = await client.get(
        "/api/v1/assets",
        headers=headers,
        params={
            "script_id": str(script.id),
            "project_id": str(project.id),
            "has_image": "true",
        },
    )
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()["data"]["items"]] == [asset["id"]]

    bound = await client.post(
        f"/api/v1/shots/{shot.id}/assets",
        headers=headers,
        json={
            "base_version": shot.current_version,
            "asset_ids": [asset["id"]],
        },
    )
    assert bound.status_code == 200, bound.text
    bound_assets = bound.json()["data"]["shot"]["assets"]
    uploaded_ref = next(item for item in bound_assets if item["asset_id"] == asset["id"])
    assert uploaded_ref["relation_source"] == "REFERENCE"
    assert uploaded_ref["reference_status"] == "ACTIVE"
    assert uploaded_ref["thumbnail_url"].startswith("memory://")


@pytest.mark.asyncio
async def test_asset_image_upload_rejects_oversize_or_spoofed_files(
    client,
    session,
    storage,
) -> None:
    login = await register_and_login(client, "asset-upload-invalid@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    project = await _create_project(client, login["access_token"], "上传校验项目")

    oversize = await client.post(
        "/api/v1/assets/image-uploads",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "project_id": project["id"],
            "asset_type": "PROP",
            "name": "超大图片",
            "description": "超大图片校验",
            "metadata": {},
            "filename": "large.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 8 * 1024 * 1024 + 1,
        },
    )
    assert oversize.status_code == 413, oversize.text
    assert oversize.json()["data"]["error_code"] == "FILE_VALIDATION_FAILED"

    unsupported = await client.post(
        "/api/v1/assets/image-uploads",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "project_id": project["id"],
            "asset_type": "PROP",
            "name": "不支持格式",
            "description": "不支持格式校验",
            "metadata": {},
            "filename": "animation.gif",
            "content_type": "image/gif",
            "size_bytes": 100,
        },
    )
    assert unsupported.status_code == 422, unsupported.text
    assert unsupported.json()["data"]["error_code"] == "FILE_VALIDATION_FAILED"

    init = await client.post(
        "/api/v1/assets/image-uploads",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "project_id": project["id"],
            "asset_type": "PROP",
            "name": "伪造 PNG",
            "description": "伪造文件头校验",
            "metadata": {},
            "filename": "spoofed.png",
            "content_type": "image/png",
            "size_bytes": 8,
        },
    )
    assert init.status_code == 201, init.text
    ticket = init.json()["data"]
    storage.put(storage.last_key, b"not-png!", "image/png")
    complete = await client.post(
        f"/api/v1/assets/image-uploads/{ticket['asset_id']}/complete",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "media_object_id": ticket["media_object_id"],
            "size_bytes": 8,
            "content_type": "image/png",
        },
    )
    assert complete.status_code == 422, complete.text
    assert complete.json()["data"]["error_code"] == "FILE_VALIDATION_FAILED"

    visible_assets = await client.get(
        "/api/v1/assets",
        headers=headers,
        params={"project_id": project["id"], "has_image": "true"},
    )
    assert visible_assets.status_code == 200
    assert visible_assets.json()["data"]["total"] == 0

    await session.rollback()
    media = await session.scalar(
        select(MediaObject).where(
            MediaObject.id == uuid.UUID(ticket["media_object_id"])
        )
    )
    assert media is not None
    assert media.status == "UPLOADING"


@pytest.mark.asyncio
async def test_asset_image_upload_requires_name_and_description(client) -> None:
    login = await register_and_login(client, "asset-upload-required@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    project = await _create_project(client, login["access_token"], "必填字段项目")

    response = await client.post(
        "/api/v1/assets/image-uploads",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "project_id": project["id"],
            "asset_type": "CHARACTER",
            "name": "   ",
            "description": "",
            "metadata": {},
            "filename": "required.png",
            "content_type": "image/png",
            "size_bytes": len(PNG_BYTES),
        },
    )
    assert response.status_code == 422, response.text
    assert response.json()["data"]["error_code"] == "VALIDATION_ERROR"

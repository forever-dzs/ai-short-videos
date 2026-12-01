"""MinIO 封装与 AIGC 下载门禁。"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.core.config import get_settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.db.models.media import MediaObject
from app.db.models.project import Project
from app.db.models.user import User
from app.media.aigc_label_service import AIGCLabelService
from app.media.storage import StorageService, build_storage_service


class FakeStat:
    size = 12
    content_type = "video/mp4"
    etag = "abc"
    last_modified = datetime.now(UTC)


class FakeMinio:
    def __init__(self, endpoint: str = "minio") -> None:
        self.endpoint = endpoint
        self.deleted: list[tuple[str, str]] = []
        self.uploads: list[str] = []

    def bucket_exists(self, bucket: str) -> bool:
        return True

    def presigned_put_object(self, bucket: str, key: str, expires):
        return f"http://{self.endpoint}/{bucket}/{key}?upload=1"

    def presigned_get_object(self, bucket: str, key: str, expires, response_headers=None):
        return f"http://{self.endpoint}/{bucket}/{key}?download=1"

    def stat_object(self, bucket: str, key: str) -> FakeStat:
        return FakeStat()

    def remove_object(self, bucket: str, key: str) -> None:
        self.deleted.append((bucket, key))

    def put_object(self, bucket: str, key: str, stream, length: int, content_type=None):
        self.uploads.append(key)


def test_storage_presign_head_delete() -> None:
    fake = FakeMinio()
    service = StorageService(fake, get_settings())
    upload = service.presign_upload("users/1/file.mp4", content_type="video/mp4")
    assert upload.url.startswith("http://minio/")
    assert upload.headers["Content-Type"] == "video/mp4"
    metadata = service.validate_head("users/1/file.mp4", expected_size=12)
    assert metadata.size_bytes == 12
    service.delete("users/1/file.mp4")
    assert fake.deleted


def test_storage_presign_uses_public_endpoint(monkeypatch) -> None:
    clients: list[FakeMinio] = []

    def recording_minio(endpoint, **kwargs):
        client = FakeMinio(endpoint)
        clients.append(client)
        return client

    monkeypatch.setattr("app.media.storage.Minio", recording_minio)
    service = build_storage_service(
        get_settings().model_copy(
            update={
                "minio_endpoint": "minio:9000",
                "minio_public_endpoint": "localhost:9000",
            }
        )
    )

    upload = service.presign_upload("users/1/file.txt", content_type="text/plain")
    download = service.presign_download("users/1/file.txt")

    assert len(clients) == 2
    assert clients[0].endpoint == "minio:9000"
    assert clients[1].endpoint == "localhost:9000"
    assert upload.url.startswith("http://localhost:9000/")
    assert download.url.startswith("http://localhost:9000/")


@pytest.mark.asyncio
async def test_aigc_download_gate(session) -> None:
    import uuid

    user_id = uuid.uuid4()
    user = User(
        id=user_id,
        phone="aigc@example.com",
        password_hash="x",
    )
    session.add(user)
    await session.flush()
    media = MediaObject(
        user_id=user_id,
        bucket="moying",
        storage_key="aigc/video.mp4",
        mime_type="video/mp4",
        size_bytes=10,
        media_type="VIDEO",
        status="READY",
        aigc_label_required=True,
    )
    session.add(media)
    await session.flush()
    service = AIGCLabelService(session)
    assert not service.is_downloadable(media)
    await service.mark_processing(media, policy_version="v1")
    await service.mark_applied(
        media,
        policy_version="v1",
        payload={"explicit": True},
        content_identifier="AIGC-1",
    )
    assert service.is_downloadable(media)

    media.label_status = "FAILED"
    with pytest.raises(AppError) as error:
        service.ensure_downloadable(media)
    assert error.value.error_code == ErrorCode.AIGC_LABEL_FAILED

    exempt = MediaObject(
        user_id=user_id,
        bucket="moying",
        storage_key="aigc/uploaded.txt",
        mime_type="text/plain",
        size_bytes=10,
        media_type="NOVEL",
        status="READY",
        aigc_label_required=False,
    )
    session.add(exempt)
    await session.flush()
    assert not service.is_downloadable(exempt)
    await service.mark_not_applicable(
        exempt,
        policy_version="v1",
        reason="USER_UPLOAD_NOVEL",
    )
    assert service.is_downloadable(exempt)


@pytest.mark.asyncio
async def test_aigc_creates_derived_media_and_retries_same_policy(session, storage) -> None:
    import uuid

    storage.objects.clear()
    user = User(
        id=uuid.uuid4(),
        phone="derived-aigc@example.com",
        password_hash="x",
    )
    session.add(user)
    await session.flush()
    project = Project(user_id=user.id, name="AIGC")
    session.add(project)
    await session.flush()
    service = AIGCLabelService(session, storage)
    result = await service.store_generated_and_label(
        user_id=user.id,
        project_id=project.id,
        data=b"generated-video",
        mime_type="video/mp4",
        media_type="VIDEO_SEGMENT",
        filename="segment.mp4",
        aigc_label_required=True,
        policy_version="policy-v1",
        label_context={"segment_id": "s1"},
    )
    assert result.succeeded
    assert result.media.derived_from_media_object_id is not None
    assert result.media.label_status == "APPLIED"
    assert service.is_downloadable(result.media)
    original = await session.get(MediaObject, result.media.derived_from_media_object_id)
    assert original is not None
    assert not service.is_downloadable(original)
    assert len(storage.objects) == 2

    failing = AIGCLabelService(
        session,
        storage,
        labeler=lambda _data, _media: (_ for _ in ()).throw(ValueError("label failed")),
    )
    failed = await failing.store_generated_and_label(
        user_id=user.id,
        project_id=project.id,
        data=b"generated-image",
        mime_type="image/png",
        media_type="IMAGE",
        filename="image.png",
        aigc_label_required=True,
        policy_version="policy-v2",
    )
    assert not failed.succeeded
    assert failed.media.label_status == "FAILED"
    assert not AIGCLabelService.is_downloadable(failed.media)

    retried = await service.retry_label(failed.media)
    assert retried.succeeded
    assert retried.media.label_policy_version == "policy-v2"
    assert retried.media.derived_from_media_object_id == failed.media.derived_from_media_object_id

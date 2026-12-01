"""MinIO 统一存储服务；所有文件访问必须经过这里。"""

from __future__ import annotations

import io
import mimetypes
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import BinaryIO

from minio import Minio
from minio.error import S3Error

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError

_SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True)
class PresignedUpload:
    url: str
    method: str
    headers: dict[str, str]
    expires_at: datetime


@dataclass(frozen=True)
class StoredObjectMetadata:
    bucket: str
    key: str
    size_bytes: int
    content_type: str | None
    etag: str | None
    last_modified: datetime | None


@dataclass(frozen=True)
class PresignedDownload:
    url: str
    expires_at: datetime


class StorageService:
    """对 MinIO 的薄封装，异常统一转换为可安全返回的 StorageError。"""

    def __init__(
        self,
        client: Minio,
        settings: Settings,
        presign_client: Minio | None = None,
    ) -> None:
        self.client = client
        self.presign_client = presign_client or client
        self.settings = settings
        self.bucket = settings.minio_bucket

    def ensure_bucket(self) -> None:
        try:
            if not self.client.bucket_exists(self.bucket):
                self.client.make_bucket(self.bucket)
        except S3Error as exc:
            raise self._storage_error("初始化存储桶失败", exc) from exc

    def bucket_exists(self) -> bool:
        try:
            return bool(self.client.bucket_exists(self.bucket))
        except S3Error as exc:
            raise self._storage_error("检查存储桶失败", exc) from exc

    def presign_upload(
        self,
        storage_key: str,
        *,
        content_type: str | None = None,
    ) -> PresignedUpload:
        expires = timedelta(seconds=self.settings.minio_presign_expire_seconds)
        headers = {"Content-Type": content_type} if content_type else {}
        try:
            url = self.presign_client.presigned_put_object(
                self.bucket,
                storage_key,
                expires=expires,
            )
        except S3Error as exc:
            raise self._storage_error("生成上传地址失败", exc) from exc
        return PresignedUpload(
            url=url,
            method="PUT",
            headers=headers,
            expires_at=datetime.now(UTC) + expires,
        )

    def presign_download(
        self,
        storage_key: str,
        *,
        filename: str | None = None,
    ) -> PresignedDownload:
        expires = timedelta(seconds=self.settings.minio_presign_expire_seconds)
        response_headers: dict[str, str] = {}
        if filename:
            response_headers["response-content-disposition"] = (
                f'attachment; filename="{Path(filename).name}"'
            )
        try:
            url = self.presign_client.presigned_get_object(
                self.bucket,
                storage_key,
                expires=expires,
                response_headers=response_headers,
            )
        except S3Error as exc:
            raise self._storage_error("生成下载地址失败", exc) from exc
        return PresignedDownload(url=url, expires_at=datetime.now(UTC) + expires)

    def stat(self, storage_key: str) -> StoredObjectMetadata:
        try:
            stat = self.client.stat_object(self.bucket, storage_key)
        except S3Error as exc:
            raise self._storage_error("读取文件元数据失败", exc) from exc
        return StoredObjectMetadata(
            bucket=self.bucket,
            key=storage_key,
            size_bytes=int(stat.size),
            content_type=stat.content_type,
            etag=getattr(stat, "etag", None),
            last_modified=getattr(stat, "last_modified", None),
        )

    def read_bytes(self, storage_key: str, *, max_size_bytes: int) -> bytes:
        """读取受大小上限约束的对象内容，供服务端校验与解析。"""
        response = None
        try:
            response = self.client.get_object(self.bucket, storage_key)
            contents = response.read(max_size_bytes + 1)
            if len(contents) > max_size_bytes:
                raise AppError(
                    413,
                    ErrorCode.MEDIA_UPLOAD_INCOMPLETE,
                    "对象超过允许读取大小",
                )
            return contents
        except S3Error as exc:
            raise self._storage_error("读取文件失败", exc) from exc
        finally:
            if response is not None:
                response.close()
                response.release_conn()

    def validate_head(
        self,
        storage_key: str,
        *,
        expected_size: int | None = None,
        max_size_bytes: int | None = None,
    ) -> StoredObjectMetadata:
        metadata = self.stat(storage_key)
        if expected_size is not None and metadata.size_bytes != expected_size:
            raise AppError(
                422,
                ErrorCode.MEDIA_UPLOAD_INCOMPLETE,
                "上传对象大小与声明不一致",
                details={"expected": expected_size, "actual": metadata.size_bytes},
            )
        if max_size_bytes is not None and metadata.size_bytes > max_size_bytes:
            raise AppError(
                413,
                ErrorCode.MEDIA_UPLOAD_INCOMPLETE,
                "上传对象超过大小限制",
            )
        return metadata

    def upload_bytes(
        self,
        storage_key: str,
        data: bytes,
        *,
        content_type: str | None = None,
    ) -> None:
        stream = io.BytesIO(data)
        self._put_object(storage_key, stream, len(data), content_type)

    def upload_stream(
        self,
        storage_key: str,
        stream: BinaryIO,
        length: int,
        *,
        content_type: str | None = None,
    ) -> None:
        self._put_object(storage_key, stream, length, content_type)

    def delete(self, storage_key: str) -> None:
        try:
            self.client.remove_object(self.bucket, storage_key)
        except S3Error as exc:
            raise self._storage_error("删除文件失败", exc) from exc

    def _put_object(
        self,
        storage_key: str,
        stream: BinaryIO,
        length: int,
        content_type: str | None,
    ) -> None:
        try:
            self.client.put_object(
                self.bucket,
                storage_key,
                stream,
                length,
                content_type=content_type or "application/octet-stream",
            )
        except S3Error as exc:
            raise self._storage_error("上传文件失败", exc) from exc

    @staticmethod
    def build_storage_key(user_id: uuid.UUID, media_type: str, filename: str) -> str:
        suffix = Path(filename).suffix.lower()[:16]
        safe_name = _SAFE_FILENAME.sub("_", Path(filename).stem)[:80] or "file"
        return f"{user_id}/{media_type.lower()}/{uuid.uuid4()}-{safe_name}{suffix}"

    @staticmethod
    def guess_content_type(filename: str) -> str:
        return mimetypes.guess_type(filename)[0] or "application/octet-stream"

    @staticmethod
    def _storage_error(message: str, exc: S3Error) -> AppError:
        return AppError(
            503,
            ErrorCode.STORAGE_ERROR,
            message,
            details={"provider_code": getattr(exc, "code", None)},
            retryable=True,
        )


def build_storage_service(settings: Settings) -> StorageService:
    client = Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
        region=settings.minio_region,
    )
    public_endpoint = settings.minio_public_endpoint or settings.minio_endpoint
    public_secure = (
        settings.minio_public_secure
        if settings.minio_public_secure is not None
        else settings.minio_secure
    )
    presign_client = client
    if (
        public_endpoint != settings.minio_endpoint
        or public_secure != settings.minio_secure
    ):
        presign_client = Minio(
            public_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=public_secure,
            region=settings.minio_region,
        )
    return StorageService(client, settings, presign_client=presign_client)

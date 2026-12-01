"""容器内 MinIO 冒烟：bucket、预签名上传/下载、HEAD 与删除。"""

from __future__ import annotations

import asyncio
import uuid

import httpx

from app.core.config import Settings
from app.core.exceptions import AppError
from app.media.storage import build_storage_service


async def main() -> None:
    settings = Settings(minio_bucket=f"smoke-{uuid.uuid4().hex[:12]}")
    storage = build_storage_service(settings)
    storage.ensure_bucket()
    key = storage.build_storage_key(uuid.uuid4(), "SMOKE", "hello.txt")
    payload = b"moying-storage-smoke"
    upload = storage.presign_upload(key, content_type="text/plain")
    async with httpx.AsyncClient(timeout=20) as client:
        put = await client.put(upload.url, content=payload, headers=upload.headers)
        _assert(put.status_code == 200, put.text)
        metadata = storage.validate_head(
            key,
            expected_size=len(payload),
            max_size_bytes=settings.max_upload_size_mb * 1024 * 1024,
        )
        _assert(metadata.size_bytes == len(payload), str(metadata))
        download = storage.presign_download(key, filename="hello.txt")
        fetched = await client.get(download.url)
        _assert(fetched.status_code == 200, fetched.text)
        _assert(fetched.content == payload, "downloaded bytes differ")
    storage.delete(key)
    try:
        storage.stat(key)
    except AppError:
        pass
    else:
        raise AssertionError("deleted object still exists")
    print("storage_smoke=ok")


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


if __name__ == "__main__":
    asyncio.run(main())

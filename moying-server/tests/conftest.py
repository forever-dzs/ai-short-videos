"""测试环境：所有外部服务默认隔离，数据库使用共享内存 SQLite。"""

from __future__ import annotations

import hashlib
import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

os.environ["DEBUG"] = "false"
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite://"
os.environ["REDIS_URL"] = "redis://localhost:6379/15"
os.environ["SECRET_KEY"] = "test-secret-key-with-sufficient-entropy"
os.environ["ENCRYPTION_KEY"] = "test-encryption-key-with-sufficient-entropy"
os.environ["REFRESH_COOKIE_SECURE"] = "false"
os.environ["CORS_ORIGINS"] = "http://localhost:5173,http://127.0.0.1:5173"

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.db.models  # noqa: F401
from app.api.deps import get_event_bus, get_storage_service
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.media.storage import PresignedDownload, PresignedUpload, StoredObjectMetadata

test_engine = create_async_engine(
    "sqlite+aiosqlite://",
    poolclass=StaticPool,
)
memory_session_factory = async_sessionmaker(
    test_engine,
    expire_on_commit=False,
)


class NoopEventBus:
    async def notify(self, user_id: str, event_id: int) -> None:
        return None


@dataclass
class FakeStoredObject:
    data: bytes
    content_type: str
    last_modified: datetime


class FakeStorageService:
    def __init__(self) -> None:
        self.bucket = "test-bucket"
        self.objects: dict[str, FakeStoredObject] = {}
        self.last_key: str | None = None

    def ensure_bucket(self) -> None:
        return None

    def build_storage_key(self, user_id, media_type: str, filename: str) -> str:
        return f"{user_id}/{media_type.lower()}/{uuid.uuid4()}-{filename}"

    def presign_upload(self, storage_key: str, *, content_type: str | None = None):
        self.last_key = storage_key
        return PresignedUpload(
            url=f"memory://{self.bucket}/{storage_key}",
            method="PUT",
            headers={"Content-Type": content_type or "application/octet-stream"},
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
        )

    def presign_download(self, storage_key: str, *, filename: str | None = None):
        return PresignedDownload(
            url=f"memory://{self.bucket}/{storage_key}",
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
        )

    def put(self, storage_key: str, data: bytes, content_type: str) -> None:
        self.objects[storage_key] = FakeStoredObject(
            data=data,
            content_type=content_type,
            last_modified=datetime.now(UTC),
        )

    def validate_head(
        self,
        storage_key: str,
        *,
        expected_size: int | None = None,
        max_size_bytes: int | None = None,
    ) -> StoredObjectMetadata:
        stored = self.objects[storage_key]
        if expected_size is not None and len(stored.data) != expected_size:
            from app.core.error_codes import ErrorCode
            from app.core.exceptions import AppError

            raise AppError(
                422,
                ErrorCode.MEDIA_UPLOAD_INCOMPLETE,
                "upload size mismatch",
            )
        if max_size_bytes is not None and len(stored.data) > max_size_bytes:
            from app.core.exceptions import AppError

            raise AppError(413, "MEDIA_UPLOAD_INCOMPLETE", "upload too large")
        return StoredObjectMetadata(
            bucket=self.bucket,
            key=storage_key,
            size_bytes=len(stored.data),
            content_type=stored.content_type,
            etag="fake",
            last_modified=stored.last_modified,
        )

    def read_bytes(self, storage_key: str, *, max_size_bytes: int) -> bytes:
        return self.objects[storage_key].data[:max_size_bytes]

    def upload_bytes(
        self,
        storage_key: str,
        data: bytes,
        *,
        content_type: str | None = None,
    ) -> None:
        self.put(storage_key, data, content_type or "application/octet-stream")

    def delete(self, storage_key: str) -> None:
        self.objects.pop(storage_key, None)

    async def close(self) -> None:
        return None


@pytest_asyncio.fixture(autouse=True)
async def prepare_database():
    async with test_engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def session():
    async with memory_session_factory() as db:
        yield db


async def _override_get_db():
    async with memory_session_factory() as db:
        yield db


async def _override_event_bus():
    yield NoopEventBus()


async def _override_storage():
    yield fake_storage


fake_storage = FakeStorageService()


@pytest_asyncio.fixture
async def client():
    fake_storage.objects.clear()
    fake_storage.last_key = None
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_event_bus] = _override_event_bus
    app.dependency_overrides[get_storage_service] = _override_storage
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http
    app.dependency_overrides.clear()


@pytest.fixture
def storage() -> FakeStorageService:
    return fake_storage


@pytest.fixture
def origin_headers() -> dict[str, str]:
    return {"Origin": "http://localhost:5173"}


def phone_for_account(account: str) -> str:
    if account == "user@example.com":
        return "13800000000"
    suffix = int(hashlib.sha256(account.encode()).hexdigest()[:9], 16) % 1_000_000_000
    return f"13{suffix:09d}"


async def register_and_login(
    client: httpx.AsyncClient,
    account: str = "user@example.com",
    password: str = "StrongPassword123",
) -> dict:
    phone = phone_for_account(account)
    register = await client.post(
        "/api/v1/auth/register",
        json={"phone": phone, "password": password},
    )
    assert register.status_code == 200, register.text
    login = await client.post(
        "/api/v1/auth/login",
        json={"phone": phone, "password": password},
    )
    assert login.status_code == 200, login.text
    return login.json()["data"]


async def create_ready_model_config(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    *,
    model_type: str = "LLM",
    model_name: str = "mock-chat",
    provider: str = "mock",
    base_url: str | None = None,
    api_key: str = "test-model-key",
    is_default: bool = True,
) -> dict:
    """Create, test, and optionally promote a ModelConfig through the public API."""
    created = await client.post(
        "/api/v1/model-configs",
        headers=headers,
        json={
            "provider": provider,
            "model_type": model_type,
            "model_name": model_name,
            "base_url": base_url,
            "api_key": api_key,
            "enabled": True,
            "is_default": False,
        },
    )
    assert created.status_code == 200, created.text
    config = created.json()["data"]
    tested = await client.post(
        f"/api/v1/model-configs/{config['id']}/test",
        headers=headers,
    )
    assert tested.status_code == 200, tested.text
    assert tested.json()["data"]["status"] == "SUCCEEDED", tested.text
    if is_default:
        promoted = await client.put(
            f"/api/v1/model-configs/{config['id']}",
            headers=headers,
            json={"is_default": True},
        )
        assert promoted.status_code == 200, promoted.text
        config = promoted.json()["data"]
    return config

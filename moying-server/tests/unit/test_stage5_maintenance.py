"""Worker 并发、Maintenance 清理和 Checkpoint 回收测试。"""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.db.models.job import Job
from app.db.models.media import MediaObject
from app.db.models.novel import Novel
from app.db.models.project import Project
from app.db.models.user import User
from app.db.models.workflow import GraphRun
from app.tasks.cleanup import MaintenanceCleanupService
from app.tasks.concurrency import JobConcurrencyLimiter
from app.utils.datetime import utc_now


@pytest.mark.asyncio
async def test_worker_concurrency_limiter_isolated_by_resource() -> None:
    settings = get_settings().model_copy(
        update={
            "llm_concurrency": 2,
            "image_concurrency": 1,
            "video_concurrency": 1,
            "media_concurrency": 1,
        }
    )
    limiter = JobConcurrencyLimiter(settings)
    active = 0
    maximum = 0
    lock = asyncio.Lock()

    async def task() -> None:
        nonlocal active, maximum
        async with limiter.slot("GENERATE_SCRIPT"):
            async with lock:
                active += 1
                maximum = max(maximum, active)
            await asyncio.sleep(0.02)
            async with lock:
                active -= 1

    await asyncio.gather(*(task() for _ in range(8)))
    assert maximum == 2


@pytest.mark.asyncio
async def test_maintenance_cleanup_is_idempotent_and_clears_checkpoints(session, storage) -> None:
    user = User(phone=f"{uuid.uuid4()}@example.com", password_hash="x")
    session.add(user)
    await session.flush()
    project = Project(
        user_id=user.id,
        name="过期项目",
        deleted_at=utc_now() - timedelta(days=40),
        purge_after=utc_now() - timedelta(days=1),
    )
    session.add(project)
    await session.flush()
    referenced = MediaObject(
        user_id=user.id,
        project_id=project.id,
        bucket=storage.bucket,
        storage_key="cleanup/referenced.txt",
        mime_type="text/plain",
        size_bytes=3,
        media_type="NOVEL",
        status="READY",
    )
    orphan = MediaObject(
        user_id=user.id,
        project_id=project.id,
        bucket=storage.bucket,
        storage_key="cleanup/orphan.txt",
        mime_type="text/plain",
        size_bytes=3,
        media_type="NOVEL",
        status="DELETE_PENDING",
        deleted_at=utc_now() - timedelta(days=1),
    )
    session.add_all([referenced, orphan])
    await session.flush()
    storage.put(referenced.storage_key, b"ref", "text/plain")
    storage.put(orphan.storage_key, b"old", "text/plain")
    session.add(
        Novel(
            project_id=project.id,
            media_object_id=referenced.id,
            title="过期小说",
            original_filename="old.txt",
        )
    )
    job = Job(
        user_id=user.id,
        project_id=project.id,
        job_type="checkpoint",
        status="SUCCEEDED",
        input_payload={},
    )
    session.add(job)
    await session.flush()
    old_checkpoint = GraphRun(
        job_id=job.id,
        graph_name="script",
        graph_version="1",
        status="SUCCEEDED",
        checkpoint_ref="redis://old",
        input_snapshot={},
        created_at=utc_now() - timedelta(days=31),
    )
    recent_checkpoint = GraphRun(
        job_id=job.id,
        graph_name="script",
        graph_version="1",
        status="SUCCEEDED",
        checkpoint_ref="redis://recent",
        input_snapshot={},
        created_at=utc_now() - timedelta(days=1),
    )
    session.add_all([old_checkpoint, recent_checkpoint])
    await session.commit()
    cleanup = MaintenanceCleanupService(session, get_settings(), storage)
    first = await cleanup.run()
    second = await cleanup.run()
    assert first["media_pending"] >= 1
    assert first["media_deleted"] == 1
    assert first["checkpoints"] == 1
    assert second["media_deleted"] == 0
    assert second["checkpoints"] == 0
    referenced_after = await session.get(MediaObject, referenced.id, populate_existing=True)
    orphan_after = await session.get(MediaObject, orphan.id, populate_existing=True)
    old_after = await session.get(GraphRun, old_checkpoint.id, populate_existing=True)
    recent_after = await session.get(GraphRun, recent_checkpoint.id, populate_existing=True)
    assert referenced_after is not None and referenced_after.status == "DELETE_PENDING"
    assert orphan_after is not None and orphan_after.status == "DELETED"
    assert old_after is not None and old_after.checkpoint_ref is None
    assert recent_after is not None and recent_after.checkpoint_ref == "redis://recent"


@pytest.mark.asyncio
async def test_temp_file_cleanup_removes_only_expired_files(session, storage) -> None:
    root = Path.cwd() / "tests" / f".maintenance-{uuid.uuid4().hex}"
    root.mkdir()
    old_file = root / "old.tmp"
    new_file = root / "new.tmp"
    old_file.write_bytes(b"old")
    new_file.write_bytes(b"new")
    old_time = time.time() - 25 * 3600
    os.utime(old_file, (old_time, old_time))
    settings = get_settings().model_copy(update={"media_temp_dir": root})
    try:
        cleanup = MaintenanceCleanupService(session, settings, storage)
        assert await cleanup.cleanup_temp_files() == 1
        assert not old_file.exists()
        assert new_file.exists()
    finally:
        for path in (old_file, new_file):
            path.unlink(missing_ok=True)
        root.rmdir()

"""阶段五事件补偿与 Provider 轮询批次上限检查。"""

from __future__ import annotations

import time
import uuid
from datetime import timedelta

import pytest

from app.core.config import get_settings
from app.db.models.job import Job, ProviderTask
from app.db.models.project import Project
from app.db.models.user import User
from app.modules.provider_tasks.poller import ProviderPoller
from app.realtime.event_service import EventService
from app.utils.datetime import utc_now


class SlowQueryRegistry:
    def get(self, _name):
        class Adapter:
            async def query_video(self, _task_id):
                raise TimeoutError("provider pressure test")

        return Adapter()


@pytest.mark.asyncio
async def test_event_compensation_batches_without_page_shape_regression(session) -> None:
    user = User(phone=f"{uuid.uuid4()}@example.com", password_hash="x")
    session.add(user)
    await session.commit()
    service = EventService(session, get_settings())
    for index in range(250):
        await service.stage_event(
            user_id=user.id,
            event_type="job.progress",
            payload={"job_id": str(uuid.uuid4()), "progress": index},
        )
    await session.commit()
    started = time.perf_counter()
    page = await service.compensation(user_id=user.id, after_id=0, limit=200)
    elapsed = time.perf_counter() - started
    assert len(page.items) == 200
    assert page.has_more is True
    assert page.next_after_id == page.items[-1].event_id
    assert elapsed < 2.5


@pytest.mark.asyncio
async def test_provider_poller_limits_each_scan_to_100(session, storage) -> None:
    user = User(phone=f"{uuid.uuid4()}@example.com", password_hash="x")
    session.add(user)
    await session.flush()
    project = Project(user_id=user.id, name="轮询压力")
    session.add(project)
    await session.flush()
    job = Job(
        user_id=user.id,
        project_id=project.id,
        job_type="VIDEO_GENERATION_BATCH",
        status="WAITING_PROVIDER",
        worker_id="poll-worker",
        input_payload={},
    )
    session.add(job)
    await session.flush()
    now = utc_now() - timedelta(seconds=1)
    session.add_all(
        [
            ProviderTask(
                job_id=job.id,
                provider="mock",
                model_name="video",
                provider_task_id=f"pressure-{index}",
                status="SUBMITTED",
                request_payload={},
                next_poll_at=now,
            )
            for index in range(120)
        ]
    )
    await session.commit()
    result = await ProviderPoller(
        session,
        get_settings(),
        storage_factory=lambda: storage,
        registry=SlowQueryRegistry(),
    ).poll_once()
    assert result["polled"] == 100
    assert result["unknown"] == 100

"""SSE 拉取与幂等重试 API。"""

from __future__ import annotations

import uuid

import pytest
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models.project import Project
from app.db.models.user import User
from app.modules.jobs.service import JobService
from app.realtime.event_bus import RedisEventBus
from app.realtime.event_service import EventService
from app.realtime.sse_router import _event_stream
from tests.conftest import phone_for_account, register_and_login
from tests.integration.test_job_service import RecordingBus


class ConnectedRequest:
    async def is_disconnected(self) -> bool:
        return False


@pytest.mark.asyncio
async def test_sse_stream_reads_postgres_events_in_order(session) -> None:
    user = User(phone="sse@example.com", password_hash="x")
    session.add(user)
    await session.flush()
    await session.commit()
    redis = FakeRedis(decode_responses=True)
    bus = RedisEventBus(redis, get_settings())
    service = EventService(session, get_settings(), bus)
    first = await service.publish(
        user_id=user.id,
        event_type="job.created",
        payload={"job_id": str(uuid.uuid4()), "ts": "now"},
    )
    second = await service.publish(
        user_id=user.id,
        event_type="job.queued",
        payload={"job_id": str(uuid.uuid4()), "ts": "now"},
    )
    first_id = first.id
    second_id = second.id
    stream = _event_stream(
        request=ConnectedRequest(),
        user_id=user.id,
        after_id=0,
        session=session,
        settings=get_settings(),
        event_bus=bus,
    )
    assert await anext(stream) == ": connected\n\n"
    first_chunk = await anext(stream)
    second_chunk = await anext(stream)
    assert f"id: {first_id}" in first_chunk
    assert "event: job.created" in first_chunk
    assert f"id: {second_id}" in second_chunk
    assert "event: job.queued" in second_chunk
    await stream.aclose()
    await bus.close()


@pytest.mark.asyncio
async def test_retry_endpoint_is_idempotent_and_creates_new_job(client, session) -> None:
    login = await register_and_login(client, "retry-api@example.com")
    user = await session.scalar(
        select(User).where(User.phone == phone_for_account("retry-api@example.com"))
    )
    assert user is not None
    project = Project(user_id=user.id, name="retry-project")
    session.add(project)
    await session.commit()
    job_service = JobService(session, get_settings(), RecordingBus())
    original = await job_service.create_job(
        user_id=user.id,
        project_id=project.id,
        job_type="retry-api",
        input_payload={"fixed": True},
    )
    await job_service.mark_queued(original)
    await job_service.claim_job(original.id, "retry-worker")
    await job_service.fail(
        original.id,
        "retry-worker",
        error_code="INTERNAL_ERROR",
        message="retry me",
    )
    headers = {
        "Authorization": f"Bearer {login['access_token']}",
        "Idempotency-Key": "retry-idempotency-1",
    }
    first = await client.post(
        f"/api/v1/jobs/{original.id}/retry",
        headers=headers,
    )
    second = await client.post(
        f"/api/v1/jobs/{original.id}/retry",
        headers=headers,
    )
    assert first.status_code == 202, first.text
    assert second.status_code == 202, second.text
    assert first.json()["data"]["job_id"] == second.json()["data"]["job_id"]

    original_response = await client.get(
        f"/api/v1/jobs/{original.id}",
        headers={"Authorization": f"Bearer {login['access_token']}"},
    )
    retried_response = await client.get(
        f"/api/v1/jobs/{first.json()['data']['job_id']}",
        headers={"Authorization": f"Bearer {login['access_token']}"},
    )
    assert original_response.json()["data"]["status"] == "FAILED"
    assert retried_response.json()["data"]["parent_job_id"] == str(original.id)

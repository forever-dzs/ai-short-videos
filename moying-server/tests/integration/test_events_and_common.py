"""事件补偿、幂等和软删除基础能力。"""

from __future__ import annotations

import pytest

from app.core.config import get_settings
from app.core.idempotency import IdempotencyService
from app.core.soft_delete import SoftDeleteService
from app.db.models.project import Project
from app.db.models.user import User
from app.realtime.event_service import EventService
from tests.integration.test_job_service import RecordingBus


async def _user(session, email: str) -> User:
    user = User(phone=email, password_hash="x")
    session.add(user)
    await session.flush()
    return user


@pytest.mark.asyncio
async def test_event_compensation_user_isolation_and_permission_exclusion(session) -> None:
    first = await _user(session, "events1@example.com")
    second = await _user(session, "events2@example.com")
    await session.commit()
    service = EventService(session, get_settings(), RecordingBus())
    first_event = await service.publish(
        user_id=first.id,
        event_type="job.created",
        payload={"job_id": "a", "ts": "now"},
        job_id=None,
    )
    await service.publish(
        user_id=second.id,
        event_type="job.created",
        payload={"job_id": "b", "ts": "now"},
    )
    await service.publish(
        user_id=first.id,
        event_type="permission.changed",
        payload={"permissions_version": 2, "reason": "ROLE_CHANGED"},
    )
    page = await service.compensation(user_id=first.id, after_id=0)
    assert [item.event for item in page.items] == ["job.created"]
    assert page.next_after_id == first_event.id
    assert not page.has_more
    empty = await service.compensation(user_id=first.id, after_id=page.next_after_id)
    assert empty.items == []
    assert empty.next_after_id == page.next_after_id


@pytest.mark.asyncio
async def test_idempotency_replay_and_hash_conflict(session) -> None:
    user = await _user(session, "idem@example.com")
    await session.commit()
    service = IdempotencyService(session, get_settings())
    replay = await service.begin(
        user_id=user.id,
        endpoint="POST /test",
        key="key-1",
        request_payload={"value": 1},
    )
    assert replay is None
    await service.complete(
        user_id=user.id,
        endpoint="POST /test",
        key="key-1",
        response_status=202,
        response_payload={"code": 200, "message": "ok", "data": {}},
    )
    await session.commit()
    replay = await service.begin(
        user_id=user.id,
        endpoint="POST /test",
        key="key-1",
        request_payload={"value": 1},
    )
    assert replay is not None
    assert replay.status_code == 202
    with pytest.raises(Exception) as error:
        await service.begin(
            user_id=user.id,
            endpoint="POST /test",
            key="key-1",
            request_payload={"value": 2},
        )
    assert getattr(error.value, "error_code", None) == "IDEMPOTENCY_KEY_REUSED"


@pytest.mark.asyncio
async def test_soft_delete_and_restore(session) -> None:
    user = await _user(session, "soft@example.com")
    project = Project(user_id=user.id, name="soft-delete")
    session.add(project)
    await session.commit()
    service = SoftDeleteService(session, get_settings())
    deleted = await service.soft_delete(
        Project,
        project.id,
        user_id=user.id,
        deleted_by_field="deleted_by",
    )
    assert deleted.deleted_at is not None
    assert deleted.purge_after is not None
    restored = await service.restore(Project, project.id, user_id=user.id)
    assert restored.deleted_at is None

"""Job 生命周期、取消、租约恢复和幂等。"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from app.core.config import get_settings
from app.core.constants import JobStatus, ProviderTaskStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError, InvalidStateTransition
from app.db.models.cost import CostRecord
from app.db.models.job import Job, ProviderTask
from app.db.models.project import Project
from app.db.models.user import User
from app.modules.jobs.service import JobService
from app.tasks.dispatcher import ArqJobDispatcher, Dispatcher
from app.utils.datetime import utc_now
from tests.conftest import memory_session_factory


class RecordingBus:
    def __init__(self) -> None:
        self.events: list[tuple[str, int]] = []

    async def notify(self, user_id: str, event_id: int) -> None:
        self.events.append((user_id, event_id))


class FakeArq:
    def __init__(self) -> None:
        self.enqueued: list[uuid.UUID] = []
        self.attempts: list[int] = []

    async def enqueue(self, job_id, attempt_no: int = 0) -> bool:
        self.enqueued.append(job_id)
        self.attempts.append(attempt_no)
        return True


async def _seed_user_and_project(session) -> tuple[User, Project]:
    user = User(
        phone=f"{uuid.uuid4()}@example.com",
        password_hash="x",
    )
    session.add(user)
    await session.flush()
    project = Project(user_id=user.id, name="测试项目")
    session.add(project)
    await session.commit()
    return user, project


@pytest.mark.asyncio
async def test_job_create_dispatch_execute_complete(session) -> None:
    user, project = await _seed_user_and_project(session)
    bus = RecordingBus()
    service = JobService(session, get_settings(), bus)
    job = await service.create_job(
        user_id=user.id,
        project_id=project.id,
        job_type="noop",
        input_payload={"value": 1},
    )
    assert job.status == JobStatus.PENDING.value
    await service.mark_queued(job)
    claimed = await service.claim_job(job.id, "worker-1")
    assert claimed is not None
    assert claimed.status == JobStatus.RUNNING.value
    await service.update_progress(job.id, "worker-1", progress=50, stage="test")
    await service.complete(job.id, "worker-1", output_payload={"ok": True})
    done = await service.get(job.id, user.id)
    assert done.status == JobStatus.SUCCEEDED.value
    assert done.progress == 100
    assert bus.events


@pytest.mark.asyncio
async def test_job_cancel_enters_cancelling_then_cancelled(session) -> None:
    user, project = await _seed_user_and_project(session)
    service = JobService(session, get_settings(), RecordingBus())
    job = await service.create_job(
        user_id=user.id,
        project_id=project.id,
        job_type="long",
        input_payload={},
    )
    await service.mark_queued(job)
    await service.claim_job(job.id, "worker-cancel")
    cancelling = await service.request_cancel(job.id, user.id)
    assert cancelling.status == JobStatus.CANCELLING.value
    assert await service.worker_should_stop(job.id)
    cancelled = await service.confirm_cancelled(job.id, "worker-cancel")
    assert cancelled.status == JobStatus.CANCELLED.value
    assert cancelled.cancelled_at is not None


@pytest.mark.asyncio
async def test_worker_session_cannot_overwrite_cancelled_job(session) -> None:
    user, project = await _seed_user_and_project(session)
    service = JobService(session, get_settings(), RecordingBus())
    job = await service.create_job(
        user_id=user.id,
        project_id=project.id,
        job_type="cancel-race",
        input_payload={},
    )
    await service.mark_queued(job)
    await service.claim_job(job.id, "worker-cancel-race")
    job_id = job.id

    async with memory_session_factory() as cancel_session:
        cancel_service = JobService(cancel_session, get_settings(), RecordingBus())
        await cancel_service.request_cancel(job_id, user.id)
        await cancel_service.confirm_cancelled(job_id, "worker-cancel-race")

    assert await service.worker_should_stop(job_id)
    with pytest.raises(InvalidStateTransition):
        await service.complete(
            job_id,
            "worker-cancel-race",
            output_payload={"late": True},
        )

    await session.rollback()
    persisted = await session.get(Job, job_id, populate_existing=True)
    assert persisted is not None
    assert persisted.status == JobStatus.CANCELLED.value


@pytest.mark.asyncio
async def test_job_cancel_requests_active_provider_tasks(session) -> None:
    user, project = await _seed_user_and_project(session)
    service = JobService(session, get_settings(), RecordingBus())
    job = await service.create_job(
        user_id=user.id,
        project_id=project.id,
        job_type="video",
        input_payload={},
    )
    await service.mark_queued(job)
    await service.claim_job(job.id, "worker-provider")
    task = ProviderTask(
        job_id=job.id,
        provider="mock",
        model_name="video",
        provider_task_id="external-cancel",
        status=ProviderTaskStatus.SUBMITTED.value,
        request_payload={},
    )
    session.add(task)
    await session.commit()
    cancelling = await service.request_cancel(job.id, user.id)
    assert cancelling.status == JobStatus.CANCELLING.value
    refreshed = await session.get(ProviderTask, task.id, populate_existing=True)
    assert refreshed is not None
    assert refreshed.status == ProviderTaskStatus.CANCEL_REQUESTED.value
    assert refreshed.next_poll_at is not None


@pytest.mark.asyncio
async def test_unstarted_cancel_is_reconciled_by_maintenance(session) -> None:
    user, project = await _seed_user_and_project(session)
    service = JobService(session, get_settings(), RecordingBus())
    job = await service.create_job(
        user_id=user.id,
        project_id=project.id,
        job_type="queued-cancel",
        input_payload={},
    )
    await service.mark_queued(job)
    cancelling = await service.request_cancel(job.id, user.id)
    assert cancelling.status == JobStatus.CANCELLING.value
    result = await service.recover_expired_leases()
    assert result["recovered"] == 1
    cancelled = await service.get(job.id, user.id)
    assert cancelled.status == JobStatus.CANCELLED.value


@pytest.mark.asyncio
async def test_expired_lease_requeues_job(session) -> None:
    user, project = await _seed_user_and_project(session)
    service = JobService(session, get_settings(), RecordingBus())
    job = await service.create_job(
        user_id=user.id,
        project_id=project.id,
        job_type="lease",
        input_payload={},
    )
    await service.mark_queued(job)
    await service.claim_job(job.id, "dead-worker")
    job.lease_expires_at = utc_now() - timedelta(seconds=1)
    await session.commit()
    result = await service.recover_expired_leases()
    assert result["recovered"] == 1
    recovered = await service.get(job.id, user.id)
    assert recovered.status == JobStatus.QUEUED.value
    assert recovered.worker_id is None


@pytest.mark.asyncio
async def test_stale_worker_cannot_fail_requeued_job(session) -> None:
    user, project = await _seed_user_and_project(session)
    service = JobService(session, get_settings())
    job = await service.create_job(
        user_id=user.id,
        project_id=project.id,
        job_type="lease",
        input_payload={},
    )
    await service.mark_queued(job)
    await service.claim_job(job.id, "worker-old")
    job.lease_expires_at = utc_now() - timedelta(seconds=1)
    await session.commit()

    await service.recover_expired_leases()
    await service.fail(
        job.id,
        "worker-old",
        error_code=ErrorCode.RESOURCE_NOT_FOUND,
        message="任务领取关系不存在",
    )

    refreshed = await session.get(Job, job.id, populate_existing=True)
    assert refreshed is not None
    assert refreshed.status == JobStatus.QUEUED.value
    assert refreshed.worker_id is None


@pytest.mark.asyncio
async def test_stale_attempt_cannot_overwrite_retried_attempt(session) -> None:
    user, project = await _seed_user_and_project(session)
    service = JobService(session, get_settings(), RecordingBus())
    job = await service.create_job(
        user_id=user.id,
        project_id=project.id,
        job_type="attempt-race",
        input_payload={},
    )
    await service.mark_queued(job)

    first = await service.claim_job(job.id, "same-worker")
    assert first is not None
    assert first.attempt_no == 1
    first_attempt_no = first.attempt_no
    first.lease_expires_at = utc_now() - timedelta(seconds=1)
    await session.commit()

    await service.recover_expired_leases()
    second = await service.claim_job(job.id, "same-worker")
    assert second is not None
    assert second.attempt_no == 2

    assert await service.worker_should_stop(
        job.id,
        worker_id="same-worker",
        attempt_no=first_attempt_no,
    )
    await service.fail(
        job.id,
        "same-worker",
        attempt_no=first_attempt_no,
        error_code=ErrorCode.INTERNAL_ERROR,
        message="stale failure",
    )

    running = await session.get(Job, job.id, populate_existing=True)
    assert running is not None
    assert running.status == JobStatus.RUNNING.value
    assert running.attempt_no == 2

    await service.complete(
        job.id,
        "same-worker",
        attempt_no=second.attempt_no,
        output_payload={"ok": True},
    )
    completed = await session.get(Job, job.id, populate_existing=True)
    assert completed is not None
    assert completed.status == JobStatus.SUCCEEDED.value
    assert completed.output_payload == {"ok": True}

    attempts, total = await service.list_attempts(
        job.id,
        user.id,
        offset=0,
        limit=10,
    )
    assert total == 2
    assert sorted((item.attempt_no, item.status) for item in attempts) == [
        (1, "FAILED"),
        (2, "SUCCEEDED"),
    ]


@pytest.mark.asyncio
async def test_dispatcher_marks_queued_and_enqueues(session) -> None:
    user, project = await _seed_user_and_project(session)
    service = JobService(session, get_settings(), RecordingBus())
    job = await service.create_job(
        user_id=user.id,
        project_id=project.id,
        job_type="dispatch",
        input_payload={},
    )
    arq = FakeArq()
    dispatcher = Dispatcher(
        get_settings(),
        arq,
        RecordingBus(),
        session_factory=memory_session_factory,
    )
    count = await dispatcher.dispatch_once()
    assert count == 1
    assert arq.enqueued == [job.id]
    assert arq.attempts == [0]
    queued = await service.get(job.id, user.id)
    assert queued.status == JobStatus.QUEUED.value


def test_arq_job_id_changes_for_next_attempt() -> None:
    job_id = uuid.uuid4()
    dispatcher = ArqJobDispatcher(get_settings())

    first = dispatcher._job_id(job_id, 0)
    retry = dispatcher._job_id(job_id, 1)

    assert first.endswith(f"{job_id}:attempt-1")
    assert retry.endswith(f"{job_id}:attempt-2")
    assert first != retry


@pytest.mark.asyncio
async def test_retry_creates_new_failed_parent_link(session) -> None:
    user, project = await _seed_user_and_project(session)
    service = JobService(session, get_settings(), RecordingBus())
    job = await service.create_job(
        user_id=user.id,
        project_id=project.id,
        job_type="retry",
        input_payload={"snapshot": "fixed"},
    )
    await service.mark_queued(job)
    await service.claim_job(job.id, "worker-retry")
    await service.fail(
        job.id,
        "worker-retry",
        error_code="INTERNAL_ERROR",
        message="boom",
    )
    retried = await service.retry_job(job.id, user.id)
    original = await service.get(job.id, user.id)
    assert original.status == JobStatus.FAILED.value
    assert retried.parent_job_id == job.id
    assert retried.input_payload == {"snapshot": "fixed"}

    parent_out = await service.get_out(job.id, user.id)
    assert parent_out.has_retry_child is True
    assert parent_out.retry_child_job_id == retried.id
    assert parent_out.retryable is False

    with pytest.raises(AppError) as error:
        await service.retry_job_in_transaction(job.id, user.id)
    assert error.value.error_code == ErrorCode.JOB_ALREADY_RETRIED
    assert error.value.details["retry_job_id"] == str(retried.id)

    await service.mark_queued(retried)
    await service.claim_job(retried.id, "worker-retry-child")
    await service.fail(
        retried.id,
        "worker-retry-child",
        error_code=ErrorCode.INTERNAL_ERROR,
        message="retry child failed",
    )
    child_out = await service.get_out(retried.id, user.id)
    assert child_out.has_retry_child is False
    assert child_out.retryable is True

    resolved = await service.retry_job(retried.id, user.id)
    await service.mark_queued(resolved)
    await service.claim_job(resolved.id, "worker-resolved")
    await service.complete(resolved.id, "worker-resolved", output_payload={"ok": True})

    parent_out = await service.get_out(job.id, user.id)
    child_out = await service.get_out(retried.id, user.id)
    assert parent_out.retry_resolved_by_job_id == resolved.id
    assert child_out.retry_resolved_by_job_id == resolved.id
    assert parent_out.retryable is False

    unresolved, unresolved_total = await service.list(
        user.id,
        status=JobStatus.FAILED.value,
        job_type=None,
        project_id=None,
        offset=0,
        limit=20,
        failed_only=True,
    )
    assert unresolved == []
    assert unresolved_total == 0

    resolved_history, resolved_total = await service.list(
        user.id,
        status=JobStatus.FAILED.value,
        job_type=None,
        project_id=None,
        offset=0,
        limit=20,
        failed_only=True,
        include_resolved_failures=True,
    )
    assert resolved_total == 2
    assert {item.id for item in resolved_history} == {job.id, retried.id}

    stats = await service.stats(user.id)
    assert stats.failed_today_count == 0


@pytest.mark.asyncio
async def test_job_stats_preserve_multi_currency_shape(session) -> None:
    user, project = await _seed_user_and_project(session)
    session.add_all(
        [
            CostRecord(
                user_id=user.id,
                project_id=project.id,
                provider="mock",
                model_name="llm",
                model_type="LLM",
                usage_type="tokens",
                amount="1.25",
                currency="USD",
                source="ESTIMATED",
            ),
            CostRecord(
                user_id=user.id,
                project_id=project.id,
                provider="mock",
                model_name="llm",
                model_type="LLM",
                usage_type="tokens",
                amount="2.50",
                currency="USD",
                source="PROVIDER_REPORTED",
            ),
            CostRecord(
                user_id=user.id,
                project_id=project.id,
                provider="mock",
                model_name="image",
                model_type="IMAGE",
                usage_type="image",
                amount="8.00",
                currency="CNY",
                source="ESTIMATED",
            ),
        ]
    )
    await session.commit()
    service = JobService(session, get_settings(), RecordingBus())
    job = await service.create_job(
        user_id=user.id,
        project_id=project.id,
        job_type="stats",
        input_payload={},
    )
    await service.mark_queued(job)
    stats = await service.stats(user.id)
    assert stats.total_count == 1
    assert stats.queued_count == 1
    assert [item.currency for item in stats.today_cost.by_currency] == ["CNY", "USD"]
    usd = next(item for item in stats.today_cost.by_currency if item.currency == "USD")
    assert usd.amount == 3.75
    assert usd.estimated_amount == 1.25
    assert usd.provider_reported_amount == 2.50

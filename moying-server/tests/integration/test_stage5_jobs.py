"""第五阶段任务中心、批量 Job 与筛选测试。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models.job import Job
from app.db.models.project import Project
from app.db.models.user import User
from app.modules.jobs.service import JobService
from tests.conftest import phone_for_account, register_and_login
from tests.integration.test_job_service import RecordingBus


async def _seed_user_and_project(session, email: str) -> tuple[User, Project]:
    user = await session.scalar(select(User).where(User.phone == phone_for_account(email)))
    assert user is not None
    project = Project(user_id=user.id, name="阶段五任务")
    session.add(project)
    await session.commit()
    return user, project


async def _failed_job(
    session,
    user: User,
    project: Project,
    *,
    suffix: str,
    created_at: datetime | None = None,
) -> Job:
    job = Job(
        user_id=user.id,
        project_id=project.id,
        job_type=f"stage5-{suffix}",
        status="FAILED",
        input_payload={"snapshot": suffix, "prompt": "sensitive" * 100},
        error_code="INTERNAL_ERROR",
        error_message="failed",
        finished_at=created_at or datetime.now(UTC),
        created_at=created_at or datetime.now(UTC),
    )
    session.add(job)
    await session.commit()
    return job


@pytest.mark.asyncio
async def test_job_filters_hide_sensitive_payload_and_compute_output_summary(
    client,
    session,
) -> None:
    login = await register_and_login(client, "stage5-filter@example.com")
    user, project = await _seed_user_and_project(session, "stage5-filter@example.com")
    old = datetime.now(UTC) - timedelta(days=2)
    recent = datetime.now(UTC) - timedelta(minutes=2)
    await _failed_job(session, user, project, suffix="old", created_at=old)
    target = await _failed_job(session, user, project, suffix="target", created_at=recent)
    target.output_payload = {"ok": True, "secret_token": "must-not-leak"}
    await session.commit()
    response = await client.get(
        "/api/v1/jobs",
        headers={"Authorization": f"Bearer {login['access_token']}"},
        params={
            "failed_only": "true",
            "created_from": (recent - timedelta(seconds=10)).isoformat(),
            "created_to": (recent + timedelta(seconds=10)).isoformat(),
        },
    )
    assert response.status_code == 200, response.text
    items = response.json()["data"]["items"]
    assert [item["id"] for item in items] == [str(target.id)]
    assert "prompt" not in items[0]["input_summary"]
    assert items[0]["output_payload"] == {"ok": True}


@pytest.mark.asyncio
async def test_batch_cancel_and_retry_are_idempotent_and_partial_success(
    client,
    session,
) -> None:
    login = await register_and_login(client, "stage5-batch-job@example.com")
    user, project = await _seed_user_and_project(session, "stage5-batch-job@example.com")
    service = JobService(session, get_settings(), RecordingBus())
    active = await service.create_job(
        user_id=user.id,
        project_id=project.id,
        job_type="stage5-active",
        input_payload={},
    )
    failed = await _failed_job(session, user, project, suffix="retry")
    missing = uuid.uuid4()
    headers = {
        "Authorization": f"Bearer {login['access_token']}",
        "Idempotency-Key": "stage5-batch-job",
    }
    cancel_payload = {"job_ids": [str(active.id), str(missing)]}
    cancel = await client.post(
        "/api/v1/jobs/batch-cancel",
        headers=headers,
        json=cancel_payload,
    )
    replay = await client.post(
        "/api/v1/jobs/batch-cancel",
        headers=headers,
        json=cancel_payload,
    )
    assert cancel.status_code == 200, cancel.text
    assert cancel.json() == replay.json()
    assert [item["success"] for item in cancel.json()["data"]["items"]] == [True, False]
    refreshed = await session.get(Job, active.id, populate_existing=True)
    assert refreshed is not None and refreshed.status == "CANCELLING"

    retry_headers = {
        "Authorization": f"Bearer {login['access_token']}",
        "Idempotency-Key": "stage5-batch-retry",
    }
    retry_payload = {"job_ids": [str(failed.id), str(missing)]}
    retried = await client.post(
        "/api/v1/jobs/batch-retry",
        headers=retry_headers,
        json=retry_payload,
    )
    retried_replay = await client.post(
        "/api/v1/jobs/batch-retry",
        headers=retry_headers,
        json=retry_payload,
    )
    assert retried.status_code == 200, retried.text
    assert retried.json() == retried_replay.json()
    items = retried.json()["data"]["items"]
    assert items[0]["success"] is True
    assert items[0]["job"]["parent_job_id"] == str(failed.id)
    assert items[1]["success"] is False

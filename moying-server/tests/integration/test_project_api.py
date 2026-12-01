"""Project API 与用户隔离。"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models.user import User
from app.modules.jobs.service import JobService
from tests.conftest import phone_for_account, register_and_login


async def _create_project(client, access_token: str, name: str = "雪落长安") -> dict:
    response = await client.post(
        "/api/v1/projects",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Idempotency-Key": str(uuid.uuid4()),
        },
        json={"name": name, "description": "古风悬疑"},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


@pytest.mark.asyncio
async def test_project_create_list_detail_overview_delete_restore(client) -> None:
    login = await register_and_login(client)
    token = login["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = await _create_project(client, token)
    assert project["status"] == "ACTIVE"
    assert project["episode_total"] == 0
    assert project["cost_by_currency"] == []

    listed = await client.get("/api/v1/projects", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["data"]["total"] == 1
    detail = await client.get(f"/api/v1/projects/{project['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["name"] == "雪落长安"

    overview = await client.get(
        f"/api/v1/projects/{project['id']}/overview",
        headers=headers,
    )
    assert overview.status_code == 200
    assert overview.json()["data"]["project_id"] == project["id"]
    assert "id" not in overview.json()["data"]

    deleted = await client.delete(f"/api/v1/projects/{project['id']}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["data"]["status"] == "DELETED"
    missing = await client.get(f"/api/v1/projects/{project['id']}", headers=headers)
    assert missing.status_code == 404

    restored = await client.post(
        f"/api/v1/projects/{project['id']}/restore",
        headers=headers,
    )
    assert restored.status_code == 200
    assert restored.json()["data"]["status"] == "RESTORED"
    available = await client.get(f"/api/v1/projects/{project['id']}", headers=headers)
    assert available.status_code == 200


@pytest.mark.asyncio
async def test_project_idempotency_and_user_isolation(client) -> None:
    first = await register_and_login(client, "project-a@example.com")
    key = str(uuid.uuid4())
    headers = {
        "Authorization": f"Bearer {first['access_token']}",
        "Idempotency-Key": key,
    }
    payload = {"name": "隔离项目", "description": None}
    created = await client.post("/api/v1/projects", headers=headers, json=payload)
    replayed = await client.post("/api/v1/projects", headers=headers, json=payload)
    assert created.status_code == 201
    assert replayed.status_code == 201
    assert created.json()["data"]["id"] == replayed.json()["data"]["id"]

    client.cookies.clear()
    second = await register_and_login(client, "project-b@example.com")
    denied = await client.get(
        f"/api/v1/projects/{created.json()['data']['id']}",
        headers={"Authorization": f"Bearer {second['access_token']}"},
    )
    assert denied.status_code == 404


@pytest.mark.asyncio
async def test_project_delete_waits_for_active_jobs(client, session) -> None:
    login = await register_and_login(client, "project-jobs@example.com")
    token = login["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = await _create_project(client, token, "任务项目")
    user = await session.scalar(
        select(User).where(User.phone == phone_for_account("project-jobs@example.com"))
    )
    assert user is not None
    job = await JobService(session, get_settings()).create_job(
        user_id=user.id,
        project_id=uuid.UUID(project["id"]),
        job_type="PROJECT_TEST",
        input_payload={},
    )
    deleted = await client.delete(f"/api/v1/projects/{project['id']}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["data"]["status"] == "PENDING"
    current = await JobService(session, get_settings()).get(job.id, user.id)
    assert current.status == "CANCELLING"

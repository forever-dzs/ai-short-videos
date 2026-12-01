"""Novel 四步上传与幂等校验。"""

from __future__ import annotations

import hashlib
import uuid

import pytest

from app.core.config import get_settings
from app.core.error_codes import ErrorCode
from app.db.models.job import Job
from app.db.models.novel import Novel
from app.modules.jobs.service import JobService
from app.tasks.handlers.novel_parse import NovelParseHandler
from app.tasks.handlers.registry import WorkerJobContext
from tests.conftest import create_ready_model_config, register_and_login
from tests.integration.test_project_api import _create_project


@pytest.mark.asyncio
async def test_novel_upload_requires_complete_upload_before_parse(client, storage) -> None:
    login = await register_and_login(client, "novel@example.com")
    token = login["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = await _create_project(client, token)
    await create_ready_model_config(
        client,
        headers,
        api_key="novel-test-key",
    )
    content = "# 第一章 雪落\n\n长安城下起大雪。\n\n# 第二章 城南\n\n故人归来。".encode()
    checksum = hashlib.sha256(content).hexdigest()
    upload_key = str(uuid.uuid4())
    init = await client.post(
        f"/api/v1/projects/{project['id']}/novels/upload",
        headers={**headers, "Idempotency-Key": upload_key},
        json={
            "filename": "雪落长安.md",
            "content_type": "text/markdown",
            "size_bytes": len(content),
            "sha256": checksum,
        },
    )
    assert init.status_code == 200, init.text
    ticket = init.json()["data"]
    assert ticket["upload_method"] == "PUT"
    assert storage.last_key

    blocked = await client.post(
        f"/api/v1/novels/{ticket['novel_id']}/parse",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={},
    )
    assert blocked.status_code == 409
    assert blocked.json()["data"]["error_code"] == "NOVEL_NOT_READY"

    storage.put(storage.last_key, content, "text/markdown")
    complete_key = str(uuid.uuid4())
    complete = await client.post(
        f"/api/v1/novels/{ticket['novel_id']}/complete-upload",
        headers={**headers, "Idempotency-Key": complete_key},
        json={
            "size_bytes": len(content),
            "content_type": "text/markdown",
            "checksum": checksum,
        },
    )
    assert complete.status_code == 200, complete.text
    assert complete.json()["data"]["parse_status"] == "UPLOADED"
    replay = await client.post(
        f"/api/v1/novels/{ticket['novel_id']}/complete-upload",
        headers={**headers, "Idempotency-Key": complete_key},
        json={
            "size_bytes": len(content),
            "content_type": "text/markdown",
            "checksum": checksum,
        },
    )
    assert replay.status_code == 200
    assert replay.json()["data"]["id"] == ticket["novel_id"]

    parsed = await client.post(
        f"/api/v1/novels/{ticket['novel_id']}/parse",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={},
    )
    assert parsed.status_code == 202, parsed.text
    assert parsed.json()["data"]["status"] == "PENDING"
    detail = await client.get(f"/api/v1/novels/{ticket['novel_id']}", headers=headers)
    assert detail.json()["data"]["parse_status"] == "PARSING"

    novels = await client.get(
        f"/api/v1/projects/{project['id']}/novels",
        headers=headers,
    )
    assert novels.status_code == 200
    assert novels.json()["data"]["total"] == 1


@pytest.mark.asyncio
async def test_novel_upload_rejects_checksum_mismatch(client, storage) -> None:
    login = await register_and_login(client, "checksum@example.com")
    token = login["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = await _create_project(client, token)
    content = b"novel content"
    init = await client.post(
        f"/api/v1/projects/{project['id']}/novels/upload",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "filename": "novel.txt",
            "content_type": "text/plain",
            "size_bytes": len(content),
        },
    )
    ticket = init.json()["data"]
    storage.put(storage.last_key, content, "text/plain")
    complete = await client.post(
        f"/api/v1/novels/{ticket['novel_id']}/complete-upload",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "size_bytes": len(content),
            "content_type": "text/plain",
            "checksum": "0" * 64,
        },
    )
    assert complete.status_code == 422
    assert complete.json()["data"]["error_code"] == "CHECKSUM_MISMATCH"


@pytest.mark.asyncio
async def test_novel_parse_failure_marks_novel_and_job_retryable(
    client,
    session,
    storage,
) -> None:
    login = await register_and_login(client, "parse-fail@example.com")
    token = login["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = await _create_project(client, token)
    await create_ready_model_config(
        client,
        headers,
        api_key="failure-key",
    )
    content = b"Failure case novel."
    checksum = hashlib.sha256(content).hexdigest()
    init = await client.post(
        f"/api/v1/projects/{project['id']}/novels/upload",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "filename": "failure.txt",
            "content_type": "text/plain",
            "size_bytes": len(content),
            "sha256": checksum,
        },
    )
    ticket = init.json()["data"]
    storage.put(storage.last_key, content, "text/plain")
    complete = await client.post(
        f"/api/v1/novels/{ticket['novel_id']}/complete-upload",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "size_bytes": len(content),
            "content_type": "text/plain",
            "checksum": checksum,
        },
    )
    assert complete.status_code == 200
    parse = await client.post(
        f"/api/v1/novels/{ticket['novel_id']}/parse",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={},
    )
    job_id = uuid.UUID(parse.json()["data"]["job_id"])
    storage.objects.clear()
    service = JobService(session, get_settings())
    job = await service.claim_job(job_id, "failure-worker")
    assert job is not None
    context = WorkerJobContext(
        job_id=job.id,
        worker_id="failure-worker",
        session=session,
        service=service,
    )
    with pytest.raises(KeyError):
        await NovelParseHandler(get_settings(), storage).execute(job, context)
    await service.fail(
        job_id,
        "failure-worker",
        error_code=ErrorCode.INTERNAL_ERROR,
        message="parse failed",
    )
    novel = await session.get(Novel, uuid.UUID(ticket["novel_id"]))
    assert novel is not None
    assert novel.parse_status == "FAILED"
    failed_job = await session.get(Job, job_id)
    assert failed_job is not None
    assert failed_job.status == "FAILED"
    retried = await client.post(
        f"/api/v1/jobs/{job_id}/retry",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert retried.status_code == 202, retried.text
    retried_job_id = uuid.UUID(retried.json()["data"]["job_id"])
    assert retried_job_id != job_id
    storage.put(storage.last_key, content, "text/plain")
    retried_job = await service.claim_job(retried_job_id, "retry-worker")
    assert retried_job is not None
    retry_context = WorkerJobContext(
        job_id=retried_job.id,
        worker_id="retry-worker",
        session=session,
        service=service,
    )
    output = await NovelParseHandler(get_settings(), storage).execute(
        retried_job,
        retry_context,
    )
    await service.complete(retried_job.id, "retry-worker", output_payload=output)
    retried_novel = await session.get(
        Novel,
        uuid.UUID(ticket["novel_id"]),
        populate_existing=True,
    )
    assert retried_novel is not None
    assert retried_novel.parse_status == "PARSED"

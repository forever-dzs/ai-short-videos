"""Arq Worker 生命周期、Handler 执行与租约续约。"""

from __future__ import annotations

import asyncio
import contextlib
import socket
import uuid

from arq.connections import RedisSettings
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.constants import JobStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.core.logging import configure_logging, get_logger, redact_value
from app.db.session import get_session_factory
from app.modules.jobs.service import JobService
from app.realtime.event_bus import RedisEventBus
from app.tasks.concurrency import JobConcurrencyLimiter
from app.tasks.handlers.build import build_handler_registry
from app.tasks.handlers.registry import (
    HandlerRegistry,
    JobCancelled,
    WorkerJobContext,
)

logger = get_logger(__name__)


async def execute_job(ctx: dict, job_id: str) -> None:
    """Arq 唯一入口；队列消息只携带 job_id。"""
    settings: Settings = ctx["settings"]
    handler_registry: HandlerRegistry = ctx["handler_registry"]
    session_factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    event_bus: RedisEventBus = ctx["event_bus"]
    worker_id: str = ctx["worker_id"]
    parsed_job_id = uuid.UUID(job_id)

    async with session_factory() as session:
        service = JobService(session, settings, event_bus)
        job = await service.claim_job(parsed_job_id, worker_id)
        if job is None:
            return
        attempt_no = job.attempt_no
        job_type = job.job_type
        handler = handler_registry.get(job_type)
        if handler is None:
            await service.fail(
                parsed_job_id,
                worker_id,
                attempt_no=attempt_no,
                error_code=ErrorCode.UNSUPPORTED_JOB_TYPE,
                message=f"未注册 Job Handler: {job_type}",
            )
            return
        heartbeat = asyncio.create_task(
            _heartbeat_loop(
                parsed_job_id,
                worker_id,
                attempt_no,
                settings,
                session_factory,
                event_bus,
            )
        )
        context = WorkerJobContext(
            job_id=job.id,
            worker_id=worker_id,
            session=session,
            service=service,
            attempt_no=attempt_no,
        )
        try:
            limiter: JobConcurrencyLimiter = ctx["limiter"]
            async with limiter.slot(job_type):
                output = await handler.execute(job, context)
            current = await service.repository.get(parsed_job_id)
            if current is None:
                return
            if current.status == JobStatus.CANCELLING.value:
                await service.confirm_cancelled(
                    parsed_job_id,
                    worker_id,
                    attempt_no=attempt_no,
                )
            elif current.status in {
                JobStatus.RUNNING.value,
                JobStatus.WAITING_PROVIDER.value,
                JobStatus.WAITING_REVIEW.value,
            }:
                if current.status != JobStatus.RUNNING.value:
                    return
                await service.complete(
                    parsed_job_id,
                    worker_id,
                    attempt_no=attempt_no,
                    output_payload=output,
                )
        except JobCancelled:
            await service.confirm_cancelled(
                parsed_job_id,
                worker_id,
                attempt_no=attempt_no,
            )
        except asyncio.CancelledError:
            current = await service.repository.get(parsed_job_id)
            if current is not None and current.status == JobStatus.CANCELLING.value:
                await service.confirm_cancelled(
                    parsed_job_id,
                    worker_id,
                    attempt_no=attempt_no,
                )
            else:
                await service.fail(
                    parsed_job_id,
                    worker_id,
                    attempt_no=attempt_no,
                    error_code=ErrorCode.INTERNAL_ERROR,
                    message="Worker 被中断",
                )
            raise
        except AppError as exc:
            logger.warning(
                "job_handler_business_error",
                job_id=str(parsed_job_id),
                job_type=job_type,
                attempt_no=attempt_no,
                error_code=exc.error_code,
                error_details=exc.details,
            )
            current = await service.repository.get(parsed_job_id)
            if current is not None and current.status == JobStatus.CANCELLING.value:
                await service.confirm_cancelled(
                    parsed_job_id,
                    worker_id,
                    attempt_no=attempt_no,
                )
            else:
                await service.fail(
                    parsed_job_id,
                    worker_id,
                    attempt_no=attempt_no,
                    error_code=exc.error_code,
                    message=exc.message,
                )
        except Exception as exc:
            logger.exception(
                "job_handler_failed",
                job_id=str(parsed_job_id),
                job_type=job_type,
                attempt_no=attempt_no,
                exception_type=type(exc).__name__,
            )
            current = await service.repository.get(parsed_job_id)
            if current is not None and current.status == JobStatus.CANCELLING.value:
                await service.confirm_cancelled(
                    parsed_job_id,
                    worker_id,
                    attempt_no=attempt_no,
                )
            else:
                detail = redact_value(str(exc).strip())
                message = f"任务执行失败: {type(exc).__name__}"
                if detail:
                    message = f"{message}: {detail}"
                await service.fail(
                    parsed_job_id,
                    worker_id,
                    attempt_no=attempt_no,
                    error_code=ErrorCode.INTERNAL_ERROR,
                    message=message[:4000],
                )
        finally:
            heartbeat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await heartbeat


async def _heartbeat_loop(
    job_id: uuid.UUID,
    worker_id: str,
    attempt_no: int,
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    event_bus: RedisEventBus,
) -> None:
    """心跳使用独立 Session，避免与 Handler 的 AsyncSession 并发使用。"""
    while True:
        await asyncio.sleep(settings.job_lease_renew_seconds)
        try:
            async with session_factory() as session:
                service = JobService(session, settings, event_bus)
                if not await service.heartbeat(
                    job_id,
                    worker_id,
                    attempt_no=attempt_no,
                ):
                    logger.warning(
                        "job_lease_lost",
                        job_id=str(job_id),
                        worker_id=worker_id,
                        attempt_no=attempt_no,
                    )
                    return
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "job_heartbeat_failed",
                job_id=str(job_id),
                worker_id=worker_id,
                attempt_no=attempt_no,
            )


async def _startup(ctx: dict) -> None:
    settings: Settings = WorkerSettings.settings
    configure_logging()
    ctx["settings"] = settings
    ctx["handler_registry"] = WorkerSettings.handler_registry
    ctx["session_factory"] = WorkerSettings.session_factory
    ctx["worker_id"] = WorkerSettings.worker_id
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    ctx["event_bus"] = RedisEventBus(redis, settings)
    ctx["limiter"] = WorkerSettings.limiter


async def _shutdown(ctx: dict) -> None:
    event_bus: RedisEventBus | None = ctx.get("event_bus")
    if event_bus is not None:
        await event_bus.close()


class WorkerSettings:
    """Arq CLI 入口配置。"""

    settings = get_settings()
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    queue_name = settings.arq_queue_name
    functions = [execute_job]
    max_jobs = settings.worker_max_jobs
    job_timeout = settings.worker_job_timeout_seconds
    keep_result = 3600
    on_startup = _startup
    on_shutdown = _shutdown
    handler_registry = build_handler_registry(settings)
    limiter = JobConcurrencyLimiter(settings)
    session_factory = get_session_factory()
    worker_id = f"{socket.gethostname()}-{uuid.uuid4()}"

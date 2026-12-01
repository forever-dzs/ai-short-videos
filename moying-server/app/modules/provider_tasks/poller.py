"""Provider Poller 与 Reconciler；UNKNOWN 只查询对账，绝不盲目重提。"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.constants import JobStatus, ModelType, ProviderTaskStatus, VideoSegmentStatus
from app.core.error_codes import ErrorCode
from app.core.safe_http import SafeHttpClient
from app.core.security import decrypt_secret
from app.db.models.cost import CostRecord
from app.db.models.job import Job, ProviderTask
from app.db.models.media import MediaObject
from app.db.models.user import ModelConfig
from app.db.models.video import VideoGenerationBatch, VideoSegment
from app.media.aigc_label_service import AIGCLabelService
from app.media.storage import build_storage_service
from app.modules.costs.service import CostService
from app.modules.jobs.service import JobService
from app.providers.base import VideoQueryResult
from app.providers.registry import build_provider_registry
from app.utils.datetime import utc_now

TERMINAL_PROVIDER_STATES = {
    ProviderTaskStatus.SUCCEEDED.value,
    ProviderTaskStatus.FAILED.value,
    ProviderTaskStatus.CANCELLED.value,
}


class ProviderPoller:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        storage_factory: Callable[[], object] | None = None,
        registry=None,
        labeler=None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.storage_factory = storage_factory or (lambda: build_storage_service(settings))
        self.registry = registry or build_provider_registry(settings)
        self.labeler = labeler

    async def poll_once(self) -> dict[str, int]:
        now = utc_now()
        tasks = list(
            (
                await self.session.scalars(
                    select(ProviderTask)
                    .where(
                        ProviderTask.status.in_(
                            [
                                ProviderTaskStatus.SUBMITTED.value,
                                ProviderTaskStatus.RUNNING.value,
                                ProviderTaskStatus.UNKNOWN.value,
                                ProviderTaskStatus.CANCEL_REQUESTED.value,
                            ]
                        ),
                        ProviderTask.next_poll_at.is_not(None),
                        ProviderTask.next_poll_at <= now,
                    )
                    .order_by(ProviderTask.next_poll_at.asc())
                    .limit(100)
                    .with_for_update(skip_locked=True)
                )
            ).all()
        )
        result = {"polled": 0, "succeeded": 0, "failed": 0, "unknown": 0}
        jobs_to_finalize: set[uuid.UUID] = set()
        for task in tasks:
            result["polled"] += 1
            jobs_to_finalize.add(task.job_id)
            if not task.provider_task_id:
                await self._defer_unknown(task, now)
                result["unknown"] += 1
                continue
            try:
                adapter = self.registry.get_for_model_type(task.provider, ModelType.VIDEO)
                query_kwargs: dict = {}
                if getattr(adapter, "query_requires_credentials", False) or getattr(
                    adapter,
                    "uses_protocol_config",
                    False,
                ):
                    config_id = (task.request_payload or {}).get("model_config_id")
                    if config_id:
                        config = await self.session.get(ModelConfig, uuid.UUID(str(config_id)))
                        if config is not None:
                            query_kwargs = {
                                "base_url": config.base_url,
                                "api_key": decrypt_secret(config.api_key_encrypted, self.settings),
                                "model_name": config.model_name,
                            }
                            if getattr(adapter, "uses_protocol_config", False):
                                snapshot = (task.request_payload or {}).get(
                                    "model_config_snapshot",
                                    {},
                                )
                                query_kwargs["protocol_config"] = snapshot.get(
                                    "protocol_config",
                                    config.protocol_config,
                                )
                query = await adapter.query_video(
                    task.provider_task_id,
                    **query_kwargs,
                )
            except Exception as exc:
                task.status = ProviderTaskStatus.UNKNOWN.value
                task.error_code = ErrorCode.PROVIDER_TIMEOUT_UNKNOWN
                task.error_message = f"供应商查询失败，进入对账: {str(exc)[:500]}"
                await self._defer_unknown(task, now)
                result["unknown"] += 1
                continue
            task.last_polled_at = now
            await self._apply_query_result(task, query, now)
            if task.status == ProviderTaskStatus.SUCCEEDED.value:
                result["succeeded"] += 1
            elif task.status == ProviderTaskStatus.FAILED.value:
                result["failed"] += 1
            else:
                result["unknown"] += 1
        await self.session.flush()
        result.update(await self._finalize_jobs(jobs_to_finalize))
        await self.session.commit()
        return result

    async def _apply_query_result(
        self,
        task: ProviderTask,
        query: VideoQueryResult,
        now,
    ) -> None:
        if query.status in {"SUBMITTED", "RUNNING", "QUEUED", "PROCESSING"}:
            task.status = ProviderTaskStatus.RUNNING.value
            task.next_poll_at = now + timedelta(
                seconds=self.settings.provider_poll_interval_seconds
            )
            return
        if query.status == "SUCCEEDED":
            await self._handle_success(task, query, now)
            return
        if query.status == "FAILED":
            task.status = ProviderTaskStatus.FAILED.value
            task.error_code = query.error_code or ErrorCode.PROVIDER_TASK_FAILED
            task.error_message = query.error_message or "供应商任务失败"
            task.result_payload = query.result_payload
            task.finished_at = now
            task.next_poll_at = None
            segment = await self._task_segment(task)
            if segment is not None:
                segment.status = VideoSegmentStatus.FAILED.value
            return
        if query.status == "CANCELLED":
            task.status = ProviderTaskStatus.CANCELLED.value
            task.finished_at = now
            task.next_poll_at = None
            segment = await self._task_segment(task)
            if segment is not None:
                segment.status = VideoSegmentStatus.CANCELLED.value
            return
        await self._defer_unknown(task, now)

    async def _handle_success(self, task: ProviderTask, query: VideoQueryResult, now) -> None:
        segment = await self._task_segment(task)
        if segment is None:
            task.status = ProviderTaskStatus.SUCCEEDED.value
            task.finished_at = now
            task.next_poll_at = None
            return
        if not segment.media_object_id:
            job = await self.session.get(Job, task.job_id)
            if job is None:
                raise RuntimeError("ProviderTask 关联 Job 不存在")
            data = await self._download_result(query)
            label_result = await AIGCLabelService(
                self.session,
                self.storage_factory(),
                self.labeler,
            ).store_generated_and_label(
                user_id=job.user_id,
                project_id=segment.project_id,
                data=data,
                mime_type="video/mp4",
                media_type="VIDEO_SEGMENT",
                filename=f"segment-{segment.segment_no}.mp4",
                aigc_label_required=self.settings.aigc_label_required,
                policy_version="v1.2.2-basic",
                label_context={
                    "provider_task_id": str(task.id),
                    "segment_id": str(segment.id),
                },
            )
            segment.media_object_id = label_result.media.id
            task.result_payload = {
                **(query.result_payload or {}),
                "media_object_id": str(label_result.media.id),
                "source_media_object_id": (
                    str(label_result.media.derived_from_media_object_id)
                    if label_result.media.derived_from_media_object_id
                    else str(label_result.media.id)
                ),
                "label_status": label_result.media.label_status,
            }
        task.status = ProviderTaskStatus.SUCCEEDED.value
        task.finished_at = now
        task.next_poll_at = None
        segment.status = VideoSegmentStatus.SUCCEEDED.value
        usage = query.usage
        if usage and usage.video_seconds is not None:
            segment.duration_sec = usage.video_seconds
        if usage:
            await self._record_cost(task, usage)

    async def _record_cost(self, task: ProviderTask, usage) -> None:
        existing = await self.session.scalar(
            select(CostRecord.id).where(CostRecord.provider_task_id == task.id)
        )
        if existing is not None:
            return
        job = await self.session.get(Job, task.job_id)
        if job is None:
            return
        await CostService(self.session, self.settings).record_media_call(
            job=job,
            provider_task_id=task.id,
            provider=task.provider,
            model_name=task.model_name,
            model_type="VIDEO",
            usage=usage,
        )

    async def _finalize_jobs(self, job_ids: set[uuid.UUID]) -> dict[str, int]:
        completed = 0
        failed = 0
        for job_id in job_ids:
            job = await self.session.get(Job, job_id, populate_existing=True)
            if job is None or job.status not in {
                JobStatus.WAITING_PROVIDER.value,
                JobStatus.CANCELLING.value,
            }:
                continue
            tasks = list(
                (
                    await self.session.scalars(
                        select(ProviderTask).where(ProviderTask.job_id == job.id)
                    )
                ).all()
            )
            if not tasks or any(task.status not in TERMINAL_PROVIDER_STATES for task in tasks):
                continue
            batch = await self.session.scalar(
                select(VideoGenerationBatch).where(VideoGenerationBatch.job_id == job.id)
            )
            service = JobService(self.session, self.settings, None)
            if job.status == JobStatus.CANCELLING.value:
                if batch is not None:
                    batch.status = "CANCELLED"
                await service.confirm_cancelled(job.id, job.worker_id)
                failed += 1
                continue
            if not job.worker_id:
                if batch is not None:
                    batch.status = "FAILED"
                await service.fail(
                    job.id,
                    None,
                    error_code=ErrorCode.WORKER_LEASE_EXPIRED,
                    message="供应商结果已回收，但原 Worker 租约执行上下文不存在",
                )
                failed += 1
                continue
            if all(task.status == ProviderTaskStatus.SUCCEEDED.value for task in tasks):
                segments = await self._batch_segments(batch)
                if not await self._labels_passed(segments):
                    if batch is not None:
                        batch.status = "LABEL_FAILED"
                    await service.fail(
                        job.id,
                        job.worker_id,
                        error_code=ErrorCode.AIGC_LABEL_FAILED,
                        message="视频片段已生成，但 AIGC 标识未通过",
                    )
                    failed += 1
                    continue
                if batch is not None:
                    batch.status = "COMPLETED"
                await service.complete(
                    job.id,
                    job.worker_id,
                    output_payload={"segment_ids": [str(item.id) for item in segments]},
                )
                completed += 1
            else:
                if batch is not None:
                    batch.status = "FAILED"
                await service.fail(
                    job.id,
                    job.worker_id,
                    error_code=ErrorCode.PROVIDER_TASK_FAILED,
                    message="至少一个供应商视频任务失败",
                )
                failed += 1
        return {"jobs_completed": completed, "jobs_failed": failed}

    async def _batch_segments(self, batch: VideoGenerationBatch | None) -> list[VideoSegment]:
        if batch is None:
            return []
        return list(
            (
                await self.session.scalars(
                    select(VideoSegment).where(
                        VideoSegment.generation_batch_id == batch.id,
                        VideoSegment.deleted_at.is_(None),
                    )
                )
            ).all()
        )

    async def _labels_passed(self, segments: list[VideoSegment]) -> bool:
        media_ids = [item.media_object_id for item in segments if item.media_object_id]
        if len(media_ids) != len(segments):
            return False
        rows = list(
            (
                await self.session.scalars(select(MediaObject).where(MediaObject.id.in_(media_ids)))
            ).all()
        )
        return len(rows) == len(segments) and all(
            AIGCLabelService.is_downloadable(item) for item in rows
        )

    async def _task_segment(self, task: ProviderTask) -> VideoSegment | None:
        segment_id = (task.request_payload or {}).get("segment_id")
        return await self.session.get(VideoSegment, uuid.UUID(segment_id)) if segment_id else None

    async def _defer_unknown(self, task: ProviderTask, now) -> None:
        task.status = ProviderTaskStatus.UNKNOWN.value
        task.next_poll_at = now + timedelta(
            seconds=self.settings.provider_unknown_reconcile_seconds
        )

    async def _download_result(self, query: VideoQueryResult) -> bytes:
        if not query.result_url:
            return b"mock-video-result"
        if query.result_url.startswith("mock://"):
            return b"mock-video-result"
        async with SafeHttpClient(self.settings) as client:
            response = await client.get(
                query.result_url,
                headers=query.download_headers,
                max_bytes=self.settings.provider_max_download_bytes,
            )
            if response.status_code >= 400:
                raise OSError("Provider 结果下载失败")
            return response.content

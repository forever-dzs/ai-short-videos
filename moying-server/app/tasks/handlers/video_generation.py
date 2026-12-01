"""VIDEO_GENERATION_BATCH Job Handler。"""

from __future__ import annotations

import asyncio
import base64
import ipaddress
import time
import uuid
from decimal import Decimal
from urllib.parse import urlsplit

from sqlalchemy import select

from app.ai.services.model_resolver import resolve_media_model_for_job
from app.core.config import Settings
from app.core.constants import ModelType, ProviderTaskStatus, VideoSegmentStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.db.models.job import Job, ProviderTask
from app.db.models.media import MediaObject
from app.db.models.video import VideoGenerationBatch, VideoSegment
from app.media.aigc_label_service import AIGCLabelService
from app.media.segment_planner import SegmentPlanner
from app.media.storage import build_storage_service
from app.modules.costs.service import CostService
from app.modules.provider_tasks.service import ProviderTaskService
from app.providers.base import VideoSubmitRequest
from app.tasks.handlers.registry import BaseJobHandler, JobCancelled, WorkerJobContext

ACTIVE_PROVIDER_STATES = {
    ProviderTaskStatus.CREATED.value,
    ProviderTaskStatus.SUBMITTED.value,
    ProviderTaskStatus.RUNNING.value,
    ProviderTaskStatus.UNKNOWN.value,
    ProviderTaskStatus.CANCEL_REQUESTED.value,
}


class VideoGenerationHandler(BaseJobHandler):
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def execute(self, job: Job, context: WorkerJobContext) -> dict | None:
        batch_id = uuid.UUID(str(job.input_payload["batch_id"]))
        batch = await context.session.get(VideoGenerationBatch, batch_id)
        if batch is None:
            raise RuntimeError("视频批次不存在")
        try:
            await context.progress(10, "规划视频片段")
            model = await self._resolve_model(job, context)
            segments = await self._ensure_segments(job, batch, model, context)
            tasks = ProviderTaskService(context.session, self.settings)
            submission_gate: dict[str, float] = {}
            await context.progress(25, "提交视频任务")
            for segment in segments:
                await context.check_cancel()
                await self._submit_segment_if_needed(
                    job=job,
                    segment=segment,
                    model=model,
                    tasks=tasks,
                    context=context,
                    submission_gate=submission_gate,
                )
            await context.check_cancel()
            await context.session.flush()
            states = await self._segment_states(context, batch.id)
            if states and all(state == VideoSegmentStatus.SUCCEEDED.value for state in states):
                batch.status = "COMPLETED"
                await context.session.flush()
                return {"batch_id": str(batch.id), "segment_count": len(states)}
            if states and not any(
                state
                in {
                    VideoSegmentStatus.PLANNED.value,
                    VideoSegmentStatus.SUBMITTING.value,
                    VideoSegmentStatus.WAITING_PROVIDER.value,
                }
                for state in states
            ):
                batch.status = "FAILED"
                await context.session.flush()
                raise AppError(
                    502,
                    ErrorCode.PROVIDER_TASK_FAILED,
                    "视频片段生成失败",
                    retryable=True,
                )
            batch.status = "WAITING_PROVIDER"
            await context.session.flush()
            await context.progress(40, "等待视频供应商")
            await context.wait_for_provider("VIDEO_PROVIDER_TASKS")
            return {
                "batch_id": str(batch.id),
                "segment_count": len(segments),
                "waiting": True,
            }
        except JobCancelled:
            await context.session.rollback()
            raise

    async def _resolve_model(self, job: Job, context: WorkerJobContext):
        snapshot = job.input_payload.get("model_config_snapshot", {})
        return await resolve_media_model_for_job(
            context.session,
            self.settings,
            user_id=job.user_id,
            snapshot=snapshot,
            model_type=ModelType.VIDEO,
        )

    async def _ensure_segments(
        self,
        job: Job,
        batch: VideoGenerationBatch,
        model,
        context: WorkerJobContext,
    ) -> list[VideoSegment]:
        """按规划补齐缺失片段；重试批次中已复用片段保持不变。"""
        existing = list(
            (
                await context.session.scalars(
                    select(VideoSegment)
                    .where(VideoSegment.generation_batch_id == batch.id)
                    .order_by(VideoSegment.segment_no.asc())
                )
            ).all()
        )
        existing_by_no = {item.segment_no: item for item in existing}
        plans = SegmentPlanner(self.settings).plan(
            job.input_payload["shots"],
            aspect_ratio=job.input_payload["aspect_ratio"],
            prompt_override=job.input_payload.get("prompt_override"),
            segment_strategy=job.input_payload.get("segment_strategy", "AUTO"),
            split_by_duration=(
                not job.input_payload.get("single_shot", False)
                or bool(job.input_payload.get("split_single_shot", False))
            ),
            duration_tiers=(
                tuple(
                    Decimal(str(item))
                    for item in (job.input_payload.get("supported_video_durations") or [])
                )
                or None
            ),
        )
        model_snapshot = job.input_payload.get("model_config_snapshot") or model.snapshot
        provider = model_snapshot.get(
            "provider",
            getattr(model, "provider", model.config.provider),
        )
        model_name = model_snapshot.get(
            "model_name",
            getattr(model, "model_name", model.config.model_name),
        )
        for plan in plans:
            if plan.segment_no in existing_by_no:
                continue
            segment = VideoSegment(
                generation_batch_id=batch.id,
                project_id=batch.project_id,
                episode_id=batch.episode_id,
                shot_id=uuid.UUID(plan.shot_id),
                shot_version_id=uuid.UUID(plan.shot_version_id),
                segment_no=plan.segment_no,
                status=VideoSegmentStatus.PLANNED.value,
                duration_sec=plan.duration_sec,
                aspect_ratio=plan.aspect_ratio,
                input_snapshot={
                    "prompt": plan.prompt,
                    "asset_version_ids": plan.asset_version_ids,
                    "target_duration_sec": str(plan.duration_sec),
                    "aspect_ratio": plan.aspect_ratio,
                    "provider": provider,
                    "model": model_name,
                    "model_config_snapshot": model_snapshot,
                    "model_parameters": {},
                    "reference_assets": plan.reference_assets,
                    "reference_media": [],
                    "reference_media_limit": job.input_payload.get(
                        "reference_media_limit",
                        self.settings.video_max_reference_media,
                    ),
                    "price_snapshot": job.input_payload.get("price_snapshot", {}),
                    "price_version": job.input_payload.get("price_version"),
                },
            )
            context.session.add(segment)
            existing_by_no[plan.segment_no] = segment
        await context.session.flush()
        return [existing_by_no[segment_no] for segment_no in sorted(existing_by_no)]

    async def _submit_segment_if_needed(
        self,
        *,
        job: Job,
        segment: VideoSegment,
        model,
        tasks: ProviderTaskService,
        context: WorkerJobContext,
        submission_gate: dict[str, float] | None = None,
    ) -> None:
        if segment.status == VideoSegmentStatus.SUCCEEDED.value:
            return
        task = (
            await context.session.get(ProviderTask, segment.provider_task_id)
            if segment.provider_task_id
            else None
        )
        if task is not None and task.status in ACTIVE_PROVIDER_STATES:
            segment.status = VideoSegmentStatus.WAITING_PROVIDER.value
            if task.status in {
                ProviderTaskStatus.SUBMITTED.value,
                ProviderTaskStatus.RUNNING.value,
                ProviderTaskStatus.UNKNOWN.value,
                ProviderTaskStatus.CANCEL_REQUESTED.value,
            }:
                return
        if task is not None and task.status == ProviderTaskStatus.FAILED.value:
            segment.status = VideoSegmentStatus.FAILED.value
            return
        if task is not None and task.status == ProviderTaskStatus.SUCCEEDED.value:
            segment.status = VideoSegmentStatus.SUCCEEDED.value
            return
        if task is not None and task.status == ProviderTaskStatus.CANCELLED.value:
            segment.status = VideoSegmentStatus.CANCELLED.value
            return
        if task is None:
            provider = getattr(model, "provider", model.config.provider)
            model_name = getattr(model, "model_name", model.config.model_name)
            task = await tasks.create(
                job_id=job.id,
                provider=provider,
                model_name=model_name,
                request_payload={
                    "segment_id": str(segment.id),
                    "model_config_id": str(model.config.id),
                    "prompt": segment.input_snapshot["prompt"],
                    "input_snapshot": segment.input_snapshot,
                },
            )
            segment.provider_task_id = task.id
        segment.status = VideoSegmentStatus.SUBMITTING.value
        try:
            provider = getattr(model, "provider", model.config.provider)
            model_name = getattr(model, "model_name", model.config.model_name)
            base_url = getattr(model, "base_url", model.config.base_url)
            reference_media = await self._reference_media_for_segment(
                segment,
                context,
                model,
            )
            segment.input_snapshot = {
                **segment.input_snapshot,
                "reference_media": reference_media,
            }
            first_frame = next(
                (
                    item
                    for item in reference_media
                    if item.get("media_role") == "first_frame"
                ),
                None,
            )
            last_frame = next(
                (
                    item
                    for item in reference_media
                    if item.get("media_role") == "last_frame"
                ),
                None,
            )
            reference_images = [
                item
                for item in reference_media
                if item.get("media_role") in {None, "reference_image"}
            ]
            submitted = await self._submit_video_with_rate_limit(
                model=model,
                request=VideoSubmitRequest(
                    provider=provider,
                    model_name=model_name,
                    api_key=model.api_key,
                    base_url=base_url,
                    prompt=segment.input_snapshot["prompt"],
                    duration_sec=segment.duration_sec,
                    aspect_ratio=segment.aspect_ratio,
                    reference_media=reference_media,
                    metadata={"segment_id": str(segment.id)},
                    protocol_config=getattr(model, "protocol_config", None),
                    first_frame=first_frame,
                    last_frame=last_frame,
                    reference_images=reference_images,
                ),
                context=context,
                submission_gate=submission_gate,
            )
            await tasks.mark_submitted(
                task,
                provider_task_id=submitted.provider_task_id,
                response_payload=submitted.response_payload,
            )
            segment.status = VideoSegmentStatus.WAITING_PROVIDER.value
            if submitted.usage is not None:
                await CostService(context.session, self.settings).record_media_call(
                    job=job,
                    provider_task_id=task.id,
                    provider=provider,
                    model_name=model_name,
                    model_type="VIDEO",
                    usage=submitted.usage,
                )
        except (TimeoutError, OSError) as exc:
            await tasks.mark_unknown(task, message=f"供应商提交超时: {str(exc)[:500]}")
            segment.status = VideoSegmentStatus.WAITING_PROVIDER.value
        except AppError as exc:
            if exc.error_code == ErrorCode.PROVIDER_RATE_LIMITED:
                await tasks.mark_failed(
                    task,
                    error_code=exc.error_code,
                    message=exc.message,
                )
                segment.status = VideoSegmentStatus.FAILED.value
            elif exc.retryable or exc.status_code >= 500:
                await tasks.mark_unknown(task, message=exc.message)
                segment.status = VideoSegmentStatus.WAITING_PROVIDER.value
            else:
                await tasks.mark_failed(
                    task,
                    error_code=exc.error_code,
                    message=exc.message,
                )
                segment.status = VideoSegmentStatus.FAILED.value
        except Exception as exc:
            # 未拿到明确拒绝响应时一律按“可能已接收”处理，禁止盲目重提。
            await tasks.mark_unknown(task, message=f"供应商提交结果未知: {str(exc)[:500]}")
            segment.status = VideoSegmentStatus.WAITING_PROVIDER.value

    async def _submit_video_with_rate_limit(
        self,
        *,
        model,
        request: VideoSubmitRequest,
        context: WorkerJobContext,
        submission_gate: dict[str, float] | None,
    ):
        retries = 0
        while True:
            await self._pace_submission(model, submission_gate)
            try:
                return await model.adapter.submit_video(request)
            except AppError as exc:
                if exc.error_code != ErrorCode.PROVIDER_RATE_LIMITED or retries >= 1:
                    raise
                retries += 1
                await context.check_cancel()

    @staticmethod
    async def _pace_submission(model, submission_gate: dict[str, float] | None) -> None:
        if submission_gate is None:
            return
        rate = getattr(model.adapter, "max_submissions_per_minute", None)
        if not isinstance(rate, int) or rate <= 0:
            return
        interval = 60 / rate
        last_submitted_at = submission_gate.get("last_submitted_at")
        if last_submitted_at is not None:
            delay = interval - (time.monotonic() - last_submitted_at)
            if delay > 0:
                await asyncio.sleep(delay)
        submission_gate["last_submitted_at"] = time.monotonic()

    async def _reference_media_for_segment(
        self,
        segment: VideoSegment,
        context: WorkerJobContext,
        model,
    ) -> list[dict]:
        reference_assets = segment.input_snapshot.get("reference_assets", [])
        if not reference_assets:
            return []
        reference_media_limit = int(
            segment.input_snapshot.get(
                "reference_media_limit",
                self.settings.video_max_reference_media,
            )
        )
        media_ids = []
        for item in reference_assets:
            try:
                media_ids.append(uuid.UUID(str(item["media_object_id"])))
            except (KeyError, TypeError, ValueError):
                continue
        media_rows = {
            row.id: row
            for row in (
                await context.session.scalars(
                    select(MediaObject).where(MediaObject.id.in_(media_ids))
                )
            ).all()
        }
        storage = build_storage_service(self.settings)
        result: list[dict] = []
        for item in reference_assets:
            try:
                media_id = uuid.UUID(str(item["media_object_id"]))
            except (KeyError, TypeError, ValueError):
                continue
            media = media_rows.get(media_id)
            if not AIGCLabelService.is_downloadable(media):
                continue
            try:
                signed_url = storage.presign_download(media.storage_key).url
            except Exception:
                continue
            provider_url = signed_url
            private_url = self._is_private_reference_url(signed_url)
            if private_url and not getattr(
                model.adapter,
                "supports_reference_data_urls",
                False,
            ):
                raise AppError(
                    422,
                    ErrorCode.MODEL_CONFIG_INVALID,
                    "参考图仅生成了内网地址，当前供应商无法访问",
                    details={"asset_version_id": item.get("asset_version_id")},
                )
            if private_url:
                inline_limit = min(
                    getattr(model.adapter, "max_inline_reference_bytes", 5 * 1024 * 1024),
                    self.settings.provider_max_download_bytes,
                )
                try:
                    data = await asyncio.to_thread(
                        storage.read_bytes,
                        media.storage_key,
                        max_size_bytes=inline_limit,
                    )
                except Exception as exc:
                    raise AppError(
                        422,
                        ErrorCode.MODEL_CONFIG_INVALID,
                        "参考图无法转换为供应商可访问地址",
                        details={"asset_version_id": item.get("asset_version_id")},
                    ) from exc
                encoded = base64.b64encode(data).decode("ascii")
                provider_url = f"data:{media.mime_type};base64,{encoded}"
            result.append(
                {
                    "url": provider_url,
                    "asset_id": item.get("asset_id"),
                    "asset_version_id": item.get("asset_version_id"),
                    "asset_name": item.get("asset_name"),
                    "asset_type": item.get("asset_type"),
                    "media_role": item.get("media_role"),
                    "label": f"参考图 {len(result) + 1}",
                }
            )
            if len(result) >= reference_media_limit:
                break
        return result

    def _is_private_reference_url(self, value: str) -> bool:
        host = urlsplit(value).hostname
        if not host:
            return False
        normalized = host.lower().rstrip(".")
        internal_minio_host = urlsplit(
            f"//{self.settings.minio_endpoint}"
        ).hostname
        if (
            normalized == "localhost"
            or normalized.endswith(".local")
            or normalized == internal_minio_host
            or "." not in normalized
        ):
            return True
        try:
            address = ipaddress.ip_address(normalized)
        except ValueError:
            return normalized == "host.docker.internal"
        return (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_unspecified
        )

    async def _segment_states(self, context: WorkerJobContext, batch_id: uuid.UUID) -> list[str]:
        return list(
            (
                await context.session.scalars(
                    select(VideoSegment.status)
                    .where(VideoSegment.generation_batch_id == batch_id)
                    .order_by(VideoSegment.segment_no.asc())
                )
            ).all()
        )

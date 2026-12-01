"""视频生成 Job 重试：创建新批次并复用已成功且合规的片段。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from app.core.constants import ProviderTaskStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.db.models.job import Job, ProviderTask
from app.db.models.media import MediaObject
from app.db.models.video import VideoGenerationBatch, VideoSegment
from app.media.aigc_label_service import AIGCLabelService
from app.utils.json import hash_json

if TYPE_CHECKING:
    from app.modules.jobs.service import JobService


async def retry_video_generation(
    service: JobService,
    original: Job,
) -> tuple[Job, object]:
    """
    视频重试必须形成新 Batch + 新 Job。

    成功产物只在新 Segment 中建立复用引用，原 Segment、ProviderTask 和成本归属不迁移。
    """
    batch = await service.session.scalar(
        select(VideoGenerationBatch).where(VideoGenerationBatch.job_id == original.id)
    )
    if batch is None:
        raise AppError(409, ErrorCode.JOB_NOT_RETRYABLE, "原视频批次不存在")
    chain = await _batch_chain(service, batch)
    await _reject_unreconciled_tasks(service, chain)
    retried_batch = VideoGenerationBatch(
        user_id=original.user_id,
        project_id=batch.project_id,
        episode_id=batch.episode_id,
        source_episode_version_id=batch.source_episode_version_id,
        retry_of_batch_id=batch.id,
        status="PLANNING",
        input_snapshot={
            **batch.input_snapshot,
            "retry_of_batch_id": str(batch.id),
            "retry_of_job_id": str(original.id),
        },
    )
    service.session.add(retried_batch)
    await service.session.flush()
    input_payload = {
        **original.input_payload,
        "batch_id": str(retried_batch.id),
        "retry_of_batch_id": str(batch.id),
    }
    retried, event = await service.create_job_in_transaction(
        user_id=original.user_id,
        project_id=original.project_id,
        parent_job_id=original.id,
        job_type=original.job_type,
        input_payload=input_payload,
        priority=original.priority,
        max_attempts=original.max_attempts,
        queue_name=original.queue_name,
    )
    retried_batch.job_id = retried.id
    await _copy_reusable_segments(service, chain, retried_batch)
    return retried, event


async def _batch_chain(
    service: JobService,
    current: VideoGenerationBatch,
) -> list[VideoGenerationBatch]:
    chain = [current]
    seen = {current.id}
    batch = current
    while batch.retry_of_batch_id and len(chain) < 50:
        parent = await service.session.get(VideoGenerationBatch, batch.retry_of_batch_id)
        if parent is None or parent.id in seen:
            break
        chain.append(parent)
        seen.add(parent.id)
        batch = parent
    return chain


async def _reject_unreconciled_tasks(
    service: JobService,
    chain: list[VideoGenerationBatch],
) -> None:
    batch_ids = [batch.id for batch in chain]
    segments = list(
        (
            await service.session.scalars(
                select(VideoSegment).where(
                    VideoSegment.generation_batch_id.in_(batch_ids),
                    VideoSegment.deleted_at.is_(None),
                )
            )
        ).all()
    )
    task_ids = [segment.provider_task_id for segment in segments if segment.provider_task_id]
    job_ids = [batch.job_id for batch in chain if batch.job_id]
    tasks: list[ProviderTask] = []
    if task_ids:
        tasks.extend(
            (
                await service.session.scalars(
                    select(ProviderTask).where(ProviderTask.id.in_(task_ids))
                )
            ).all()
        )
    if job_ids:
        tasks.extend(
            (
                await service.session.scalars(
                    select(ProviderTask).where(ProviderTask.job_id.in_(job_ids))
                )
            ).all()
        )
    if any(task.status == ProviderTaskStatus.UNKNOWN.value for task in tasks):
        raise AppError(
            409,
            ErrorCode.PROVIDER_TIMEOUT_UNKNOWN,
            "存在未对账的 UNKNOWN ProviderTask，请先完成对账再重试",
        )


async def _copy_reusable_segments(
    service: JobService,
    chain: list[VideoGenerationBatch],
    target_batch: VideoGenerationBatch,
) -> None:
    batch_ids = [batch.id for batch in chain]
    rows = list(
        (
            await service.session.scalars(
                select(VideoSegment)
                .where(
                    VideoSegment.generation_batch_id.in_(batch_ids),
                    VideoSegment.deleted_at.is_(None),
                )
                .order_by(VideoSegment.created_at.desc())
            )
        ).all()
    )
    canonical: dict[tuple[str, int], VideoSegment] = {}
    successful: dict[tuple[str, int, str], VideoSegment] = {}
    for segment in rows:
        key = (str(segment.shot_version_id), segment.segment_no)
        canonical.setdefault(key, segment)
        if segment.status == "SUCCEEDED" and segment.media_object_id:
            snapshot_hash = hash_json(segment.input_snapshot)
            successful.setdefault((key[0], key[1], snapshot_hash), segment)
    media_ids = [
        segment.media_object_id for segment in successful.values() if segment.media_object_id
    ]
    media_rows = {
        media.id: media
        for media in (
            await service.session.scalars(select(MediaObject).where(MediaObject.id.in_(media_ids)))
        ).all()
    }
    for key, plan_segment in canonical.items():
        candidate = successful.get((key[0], key[1], hash_json(plan_segment.input_snapshot)))
        if candidate is None:
            continue
        media = media_rows.get(candidate.media_object_id)
        if not AIGCLabelService.is_downloadable(media):
            continue
        service.session.add(
            VideoSegment(
                generation_batch_id=target_batch.id,
                project_id=target_batch.project_id,
                episode_id=target_batch.episode_id,
                shot_id=candidate.shot_id,
                shot_version_id=candidate.shot_version_id,
                segment_no=candidate.segment_no,
                provider_task_id=None,
                media_object_id=candidate.media_object_id,
                status="SUCCEEDED",
                duration_sec=candidate.duration_sec,
                aspect_ratio=candidate.aspect_ratio,
                input_snapshot=candidate.input_snapshot,
                reused_from_segment_id=candidate.id,
            )
        )
    await service.session.flush()

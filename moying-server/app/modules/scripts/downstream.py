"""Clear derived storyboard, asset, and video data before re-splitting episodes."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import JobStatus
from app.db.models.asset import ShotAssetRelation
from app.db.models.episode import Episode
from app.db.models.job import Job
from app.db.models.script import Script
from app.db.models.shot import Shot
from app.db.models.video import VideoGenerationBatch

ACTIVE_JOB_STATUSES = [
    JobStatus.PENDING.value,
    JobStatus.QUEUED.value,
    JobStatus.RUNNING.value,
    JobStatus.WAITING_PROVIDER.value,
    JobStatus.WAITING_REVIEW.value,
    JobStatus.CANCELLING.value,
]


async def active_downstream_jobs(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    episode_ids: list[uuid.UUID],
    script_id: uuid.UUID | None = None,
) -> list[Job]:
    if not episode_ids and script_id is None:
        return []
    project_ids = set(
        (await session.scalars(select(Episode.project_id).where(Episode.id.in_(episode_ids)))).all()
    )
    if script_id is not None:
        script_project_id = await session.scalar(
            select(Script.project_id).where(
                Script.id == script_id,
                Script.deleted_at.is_(None),
            )
        )
        if script_project_id is not None:
            project_ids.add(script_project_id)
    if not project_ids:
        return []
    shot_ids = list(
        (
            await session.scalars(
                select(Shot.id).where(
                    Shot.episode_id.in_(episode_ids),
                    Shot.deleted_at.is_(None),
                )
            )
        ).all()
    )
    asset_ids = (
        set(
            (
                await session.scalars(
                    select(ShotAssetRelation.asset_id).where(
                        ShotAssetRelation.shot_id.in_(shot_ids)
                    )
                )
            ).all()
        )
        if shot_ids
        else set()
    )
    batch_ids = set(
        (
            await session.scalars(
                select(VideoGenerationBatch.id).where(
                    VideoGenerationBatch.episode_id.in_(episode_ids),
                    VideoGenerationBatch.deleted_at.is_(None),
                )
            )
        ).all()
    )
    jobs = list(
        (
            await session.scalars(
                select(Job).where(
                    Job.user_id == user_id,
                    Job.project_id.in_(project_ids),
                    Job.status.in_(ACTIVE_JOB_STATUSES),
                )
            )
        ).all()
    )
    episode_id_set = set(episode_ids)
    shot_id_set = set(shot_ids)
    script_id_set = {script_id} if script_id is not None else set()

    def matches(job: Job) -> bool:
        payload = job.input_payload
        for key, allowed in (
            ("script_id", script_id_set),
            ("episode_id", episode_id_set),
            ("shot_id", shot_id_set),
            ("asset_id", asset_ids),
            ("batch_id", batch_ids),
        ):
            value = payload.get(key)
            try:
                if uuid.UUID(str(value)) in allowed:
                    return True
            except (TypeError, ValueError):
                continue
        return False

    return [job for job in jobs if matches(job)]

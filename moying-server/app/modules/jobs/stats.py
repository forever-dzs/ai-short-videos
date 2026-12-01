"""任务中心统计口径。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import JobStatus
from app.db.models.cost import CostRecord
from app.db.models.job import Job
from app.modules.jobs.schemas import CostCurrencyTotal, JobStatsOut, TodayCost
from app.utils.datetime import utc_day_start


async def load_job_stats(
    session: AsyncSession,
    user_id: uuid.UUID,
    now: datetime | None = None,
) -> JobStatsOut:
    count_rows = (
        await session.execute(
            select(Job.status, func.count()).where(Job.user_id == user_id).group_by(Job.status)
        )
    ).all()
    counts = {status: int(count) for status, count in count_rows}
    day_start = utc_day_start(now)
    failed_today = await session.scalar(
        select(func.count())
        .select_from(Job)
        .where(
            Job.user_id == user_id,
            Job.status == JobStatus.FAILED.value,
            Job.retry_resolved_by_job_id.is_(None),
            Job.finished_at >= day_start,
        )
    )
    cost_rows = (
        await session.execute(
            select(
                CostRecord.currency,
                CostRecord.source,
                func.sum(CostRecord.amount),
            )
            .where(
                CostRecord.user_id == user_id,
                CostRecord.recorded_at >= day_start,
            )
            .group_by(CostRecord.currency, CostRecord.source)
        )
    ).all()
    currency: dict[str, dict[str, Decimal]] = {}
    for code, source, amount in cost_rows:
        bucket = currency.setdefault(
            code,
            {
                "amount": Decimal("0"),
                "estimated": Decimal("0"),
                "reported": Decimal("0"),
            },
        )
        value = Decimal(amount or 0)
        bucket["amount"] += value
        if source == "ESTIMATED":
            bucket["estimated"] += value
        else:
            bucket["reported"] += value
    totals = [
        CostCurrencyTotal(
            currency=code,
            amount=values["amount"],
            estimated_amount=values["estimated"],
            provider_reported_amount=values["reported"],
        )
        for code, values in sorted(currency.items())
    ]
    return JobStatsOut(
        total_count=sum(counts.values()),
        running_count=counts.get(JobStatus.RUNNING.value, 0),
        queued_count=counts.get(JobStatus.QUEUED.value, 0),
        pending_count=counts.get(JobStatus.PENDING.value, 0),
        waiting_provider_count=counts.get(JobStatus.WAITING_PROVIDER.value, 0),
        waiting_review_count=counts.get(JobStatus.WAITING_REVIEW.value, 0),
        failed_today_count=int(failed_today or 0),
        today_cost=TodayCost(by_currency=totals),
    )

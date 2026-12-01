"""CostRecord 查询与聚合。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.cost import CostRecord


class CostRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list(
        self,
        *,
        user_id: uuid.UUID,
        project_id: uuid.UUID | None,
        job_id: uuid.UUID | None,
        model_type: str | None,
        source: str | None,
        from_at: datetime | None,
        to_at: datetime | None,
        offset: int,
        limit: int,
    ) -> tuple[list[CostRecord], int]:
        filters = [CostRecord.user_id == user_id]
        if project_id:
            filters.append(CostRecord.project_id == project_id)
        if job_id:
            filters.append(CostRecord.job_id == job_id)
        if model_type:
            filters.append(CostRecord.model_type == model_type)
        if source:
            filters.append(CostRecord.source == source)
        if from_at:
            filters.append(CostRecord.recorded_at >= from_at)
        if to_at:
            filters.append(CostRecord.recorded_at <= to_at)
        rows = list(
            (
                await self.session.scalars(
                    select(CostRecord)
                    .where(*filters)
                    .order_by(CostRecord.recorded_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(
            select(func.count()).select_from(CostRecord).where(*filters)
        )
        return rows, int(total or 0)

    async def summary(
        self,
        *,
        user_id: uuid.UUID,
        from_at: datetime,
        to_at: datetime,
    ) -> tuple[int, list[tuple]]:
        filters = [
            CostRecord.user_id == user_id,
            CostRecord.recorded_at >= from_at,
            CostRecord.recorded_at <= to_at,
        ]
        count = await self.session.scalar(
            select(func.count()).select_from(CostRecord).where(*filters)
        )
        rows = (
            await self.session.execute(
                select(
                    CostRecord.currency,
                    CostRecord.source,
                    func.sum(CostRecord.amount),
                )
                .where(*filters)
                .group_by(CostRecord.currency, CostRecord.source)
            )
        ).all()
        return int(count or 0), rows

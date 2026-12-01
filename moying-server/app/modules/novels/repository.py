"""Novel 数据访问。"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.job import Job
from app.db.models.novel import Novel, NovelChapter
from app.db.models.project import Project


class NovelRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_owned(
        self,
        novel_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        include_deleted: bool = False,
        for_update: bool = False,
    ) -> Novel | None:
        stmt = (
            select(Novel)
            .join(Project, Project.id == Novel.project_id)
            .where(Novel.id == novel_id, Project.user_id == user_id)
        )
        if not include_deleted:
            stmt = stmt.where(Novel.deleted_at.is_(None), Project.deleted_at.is_(None))
        if for_update:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt.execution_options(populate_existing=True))

    async def list_for_project(
        self,
        project_id: uuid.UUID,
        *,
        offset: int,
        limit: int,
    ) -> tuple[list[Novel], int]:
        filters = [Novel.project_id == project_id, Novel.deleted_at.is_(None)]
        rows = list(
            (
                await self.session.scalars(
                    select(Novel)
                    .where(*filters)
                    .order_by(Novel.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(select(func.count()).select_from(Novel).where(*filters))
        return rows, int(total or 0)

    async def chapters(self, novel_id: uuid.UUID) -> list[NovelChapter]:
        return list(
            (
                await self.session.scalars(
                    select(NovelChapter)
                    .where(NovelChapter.novel_id == novel_id)
                    .order_by(NovelChapter.seq.asc())
                )
            ).all()
        )

    async def active_parse_job(self, project_id: uuid.UUID, novel_id: uuid.UUID) -> Job | None:
        jobs = list(
            (
                await self.session.scalars(
                    select(Job)
                    .where(
                        Job.project_id == project_id,
                        Job.job_type == "PARSE_NOVEL",
                        Job.status.in_(
                            [
                                "PENDING",
                                "QUEUED",
                                "RUNNING",
                                "WAITING_PROVIDER",
                                "WAITING_REVIEW",
                                "CANCELLING",
                            ]
                        ),
                    )
                    .order_by(Job.created_at.desc())
                )
            ).all()
        )
        for job in jobs:
            if str((job.input_payload or {}).get("novel_id")) == str(novel_id):
                return job
        return None

    async def add(self, novel: Novel) -> None:
        self.session.add(novel)
        await self.session.flush()

    async def commit(self) -> None:
        await self.session.commit()

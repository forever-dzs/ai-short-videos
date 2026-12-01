"""Project 数据访问与批量统计查询。"""

from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.asset import Asset
from app.db.models.cost import CostRecord
from app.db.models.episode import Episode
from app.db.models.job import Job
from app.db.models.novel import Novel
from app.db.models.project import Project
from app.db.models.shot import Shot
from app.db.models.video import EpisodeVideo, VideoSegment

SortOption = Literal["created_at_desc", "updated_at_desc", "name_asc"]


class ProjectRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(
        self,
        project_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        include_deleted: bool = False,
        for_update: bool = False,
    ) -> Project | None:
        stmt = select(Project).where(
            Project.id == project_id,
            Project.user_id == user_id,
        )
        if not include_deleted:
            stmt = stmt.where(Project.deleted_at.is_(None))
        if for_update:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt.execution_options(populate_existing=True))

    async def list(
        self,
        user_id: uuid.UUID,
        *,
        keyword: str | None,
        status: str | None,
        sort: SortOption,
        offset: int,
        limit: int,
    ) -> tuple[list[Project], int]:
        filters = [Project.user_id == user_id, Project.deleted_at.is_(None)]
        if keyword:
            filters.append(Project.name.ilike(f"%{keyword.strip()}%"))
        if status:
            filters.append(Project.status == status)
        ordering = {
            "created_at_desc": Project.created_at.desc(),
            "updated_at_desc": Project.updated_at.desc(),
            "name_asc": Project.name.asc(),
        }[sort]
        rows = list(
            (
                await self.session.scalars(
                    select(Project).where(*filters).order_by(ordering).offset(offset).limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(select(func.count()).select_from(Project).where(*filters))
        return rows, int(total or 0)

    async def latest_novel_names(self, project_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
        if not project_ids:
            return {}
        rows = (
            await self.session.execute(
                select(Novel.project_id, Novel.title, Novel.original_filename, Novel.created_at)
                .where(Novel.project_id.in_(project_ids), Novel.deleted_at.is_(None))
                .order_by(Novel.project_id, Novel.created_at.desc())
            )
        ).all()
        result: dict[uuid.UUID, str] = {}
        for project_id, title, filename, _created_at in rows:
            result.setdefault(project_id, title or filename)
        return result

    async def episode_counts(
        self,
        project_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, tuple[int, int]]:
        if not project_ids:
            return {}
        rows = (
            await self.session.execute(
                select(
                    Episode.project_id,
                    func.count(Episode.id),
                    func.count(Episode.id).filter(Episode.status == "COMPLETED"),
                )
                .where(Episode.project_id.in_(project_ids), Episode.deleted_at.is_(None))
                .group_by(Episode.project_id)
            )
        ).all()
        return {project_id: (int(total), int(done)) for project_id, total, done in rows}

    async def shot_counts(self, project_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not project_ids:
            return {}
        rows = (
            await self.session.execute(
                select(Shot.project_id, func.count(Shot.id))
                .where(Shot.project_id.in_(project_ids), Shot.deleted_at.is_(None))
                .group_by(Shot.project_id)
            )
        ).all()
        return {project_id: int(total) for project_id, total in rows}

    async def storyboard_episode_counts(
        self,
        project_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, int]:
        if not project_ids:
            return {}
        rows = (
            await self.session.execute(
                select(
                    Shot.project_id,
                    func.count(func.distinct(Shot.episode_id)),
                )
                .where(
                    Shot.project_id.in_(project_ids),
                    Shot.deleted_at.is_(None),
                )
                .group_by(Shot.project_id)
            )
        ).all()
        return {project_id: int(total) for project_id, total in rows}

    async def segment_counts(
        self,
        project_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, tuple[int, int]]:
        if not project_ids:
            return {}
        rows = (
            await self.session.execute(
                select(
                    VideoSegment.project_id,
                    func.count(VideoSegment.id),
                    func.count(VideoSegment.id).filter(VideoSegment.status == "SUCCEEDED"),
                )
                .where(
                    VideoSegment.project_id.in_(project_ids),
                    VideoSegment.deleted_at.is_(None),
                )
                .group_by(VideoSegment.project_id)
            )
        ).all()
        return {project_id: (int(total), int(done)) for project_id, total, done in rows}

    async def completed_video_shot_counts(
        self,
        project_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, int]:
        if not project_ids:
            return {}
        rows = (
            await self.session.execute(
                select(
                    VideoSegment.project_id,
                    VideoSegment.shot_id,
                    VideoSegment.generation_batch_id,
                    func.count(VideoSegment.id),
                    func.count(VideoSegment.id).filter(VideoSegment.status == "SUCCEEDED"),
                )
                .where(
                    VideoSegment.project_id.in_(project_ids),
                    VideoSegment.deleted_at.is_(None),
                )
                .group_by(
                    VideoSegment.project_id,
                    VideoSegment.shot_id,
                    VideoSegment.generation_batch_id,
                )
            )
        ).all()
        completed: dict[uuid.UUID, set[uuid.UUID]] = {}
        for project_id, shot_id, _batch_id, total, done in rows:
            if int(total) == int(done):
                completed.setdefault(project_id, set()).add(shot_id)
        return {project_id: len(shot_ids) for project_id, shot_ids in completed.items()}

    async def episode_video_counts(self, project_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not project_ids:
            return {}
        rows = (
            await self.session.execute(
                select(EpisodeVideo.project_id, func.count(EpisodeVideo.id))
                .where(
                    EpisodeVideo.project_id.in_(project_ids),
                    EpisodeVideo.deleted_at.is_(None),
                )
                .group_by(EpisodeVideo.project_id)
            )
        ).all()
        return {project_id: int(total) for project_id, total in rows}

    async def asset_counts(self, project_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not project_ids:
            return {}
        rows = (
            await self.session.execute(
                select(Asset.project_id, func.count(Asset.id))
                .where(Asset.project_id.in_(project_ids), Asset.deleted_at.is_(None))
                .group_by(Asset.project_id)
            )
        ).all()
        return {project_id: int(total) for project_id, total in rows}

    async def cost_totals(
        self,
        project_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, dict[str, dict[str, object]]]:
        if not project_ids:
            return {}
        rows = (
            await self.session.execute(
                select(
                    CostRecord.project_id,
                    CostRecord.currency,
                    CostRecord.source,
                    func.sum(CostRecord.amount),
                )
                .where(CostRecord.project_id.in_(project_ids))
                .group_by(CostRecord.project_id, CostRecord.currency, CostRecord.source)
            )
        ).all()
        result: dict[uuid.UUID, dict[str, dict[str, object]]] = {}
        for project_id, currency, source, amount in rows:
            if project_id is None:
                continue
            bucket = result.setdefault(project_id, {}).setdefault(
                currency,
                {"amount": 0, "estimated": 0, "reported": 0},
            )
            value = amount or 0
            bucket["amount"] = bucket["amount"] + value
            if source == "ESTIMATED":
                bucket["estimated"] = bucket["estimated"] + value
            else:
                bucket["reported"] = bucket["reported"] + value
        return result

    async def active_jobs(self, project_id: uuid.UUID) -> list[Job]:
        return list(
            (
                await self.session.scalars(
                    select(Job).where(
                        Job.project_id == project_id,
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
                )
            ).all()
        )

    async def project_novels(self, project_id: uuid.UUID) -> list[Novel]:
        return list(
            (await self.session.scalars(select(Novel).where(Novel.project_id == project_id))).all()
        )

    async def commit(self) -> None:
        await self.session.commit()

"""Script 数据访问。"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.episode import Episode
from app.db.models.project import Project
from app.db.models.script import Script, ScriptVersion


class ScriptRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_owned(
        self,
        script_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        include_deleted: bool = False,
        for_update: bool = False,
    ) -> Script | None:
        stmt = (
            select(Script)
            .join(Project, Project.id == Script.project_id)
            .where(Script.id == script_id, Project.user_id == user_id)
        )
        if not include_deleted:
            stmt = stmt.where(Script.deleted_at.is_(None), Project.deleted_at.is_(None))
        if for_update:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt.execution_options(populate_existing=True))

    async def list_for_project(
        self,
        project_id: uuid.UUID,
        *,
        offset: int,
        limit: int,
    ) -> tuple[list[Script], int]:
        filters = [Script.project_id == project_id, Script.deleted_at.is_(None)]
        rows = list(
            (
                await self.session.scalars(
                    select(Script)
                    .where(*filters)
                    .order_by(Script.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(select(func.count()).select_from(Script).where(*filters))
        return rows, int(total or 0)

    async def version(
        self,
        script_id: uuid.UUID,
        version_no: int,
    ) -> ScriptVersion | None:
        return await self.session.scalar(
            select(ScriptVersion).where(
                ScriptVersion.script_id == script_id,
                ScriptVersion.version_no == version_no,
            )
        )

    async def latest_version(self, script_id: uuid.UUID) -> ScriptVersion | None:
        return await self.session.scalar(
            select(ScriptVersion)
            .where(ScriptVersion.script_id == script_id)
            .order_by(ScriptVersion.version_no.desc())
            .limit(1)
        )

    async def list_versions(
        self,
        script_id: uuid.UUID,
        *,
        offset: int,
        limit: int,
    ) -> tuple[list[ScriptVersion], int]:
        rows = list(
            (
                await self.session.scalars(
                    select(ScriptVersion)
                    .where(ScriptVersion.script_id == script_id)
                    .order_by(ScriptVersion.version_no.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(
            select(func.count())
            .select_from(ScriptVersion)
            .where(ScriptVersion.script_id == script_id)
        )
        return rows, int(total or 0)

    async def episodes(self, script_id: uuid.UUID) -> list[Episode]:
        return list(
            (
                await self.session.scalars(
                    select(Episode).where(
                        Episode.script_id == script_id,
                        Episode.deleted_at.is_(None),
                    )
                )
            ).all()
        )

    async def commit(self) -> None:
        await self.session.commit()

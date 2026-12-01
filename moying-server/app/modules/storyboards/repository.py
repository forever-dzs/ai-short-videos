"""Shot、ShotVersion 与资产关系查询。"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models.asset import Asset, AssetVersion, ShotAssetRelation
from app.db.models.episode import Episode
from app.db.models.project import Project
from app.db.models.script import Script
from app.db.models.shot import Shot, ShotVersion
from app.db.models.video import VideoSegment


class StoryboardRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_owned_shot(
        self,
        shot_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Shot | None:
        stmt = (
            select(Shot)
            .join(Project, Project.id == Shot.project_id)
            .where(
                Shot.id == shot_id,
                Project.user_id == user_id,
                Shot.deleted_at.is_(None),
                Project.deleted_at.is_(None),
            )
        )
        if for_update:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt.execution_options(populate_existing=True))

    async def list_for_episode(
        self,
        episode_id: uuid.UUID,
        *,
        offset: int,
        limit: int,
    ) -> tuple[list[Shot], int]:
        filters = [Shot.episode_id == episode_id, Shot.deleted_at.is_(None)]
        rows = list(
            (
                await self.session.scalars(
                    select(Shot)
                    .where(*filters)
                    .order_by(Shot.shot_no.asc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(select(func.count()).select_from(Shot).where(*filters))
        return rows, int(total or 0)

    async def versions_for_shot(self, shot_id: uuid.UUID) -> list[ShotVersion]:
        return list(
            (
                await self.session.scalars(
                    select(ShotVersion)
                    .where(ShotVersion.shot_id == shot_id)
                    .order_by(ShotVersion.version_no.desc())
                )
            ).all()
        )

    async def current_versions(
        self,
        shots: list[Shot],
    ) -> dict[uuid.UUID, ShotVersion]:
        if not shots:
            return {}
        ids = [shot.id for shot in shots]
        rows = list(
            (
                await self.session.scalars(select(ShotVersion).where(ShotVersion.shot_id.in_(ids)))
            ).all()
        )
        lookup = {(row.shot_id, row.version_no): row for row in rows}
        return {
            shot.id: lookup[(shot.id, shot.current_version)]
            for shot in shots
            if (shot.id, shot.current_version) in lookup
        }

    async def relations(self, shot_version_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict]]:
        if not shot_version_ids:
            return {}
        current_version = aliased(AssetVersion)
        rows = (
            await self.session.execute(
                select(
                    ShotAssetRelation.id,
                    ShotAssetRelation.shot_id,
                    ShotAssetRelation.asset_id,
                    ShotAssetRelation.asset_version_id,
                    ShotAssetRelation.relation_type,
                    ShotAssetRelation.relation_source,
                    ShotAssetRelation.prompt_reference_enabled,
                    Asset.name,
                    Asset.asset_type,
                    Asset.description,
                    Asset.deleted_at,
                    AssetVersion.prompt,
                    AssetVersion.media_object_id,
                    current_version.prompt.label("current_prompt"),
                    current_version.metadata_.label("current_metadata"),
                )
                .join(Asset, Asset.id == ShotAssetRelation.asset_id)
                .join(
                    AssetVersion,
                    AssetVersion.id == ShotAssetRelation.asset_version_id,
                    isouter=True,
                )
                .join(
                    current_version,
                    (current_version.asset_id == Asset.id)
                    & (current_version.version_no == Asset.current_version),
                    isouter=True,
                )
                .where(ShotAssetRelation.shot_version_id.in_(shot_version_ids))
                .order_by(ShotAssetRelation.created_at.asc(), ShotAssetRelation.id.asc())
            )
        ).all()
        result: dict[uuid.UUID, list[dict]] = {}
        for row in rows:
            current_metadata = row.current_metadata or {}
            asset_prompt = (
                current_metadata.get("base_prompt")
                or current_metadata.get("visual_prompt")
                or row.current_prompt
                or row.prompt
            )
            result.setdefault(row.shot_id, []).append(
                {
                    "id": row.id,
                    "asset_id": row.asset_id,
                    "asset_version_id": row.asset_version_id,
                    "asset_name": row.name,
                    "asset_type": row.asset_type,
                    "asset_prompt": asset_prompt,
                    "asset_description": row.description,
                    "relation_type": row.relation_type,
                    "relation_source": row.relation_source,
                    "prompt_reference_enabled": row.prompt_reference_enabled,
                    "media_object_id": row.media_object_id,
                    "asset_deleted_at": row.deleted_at,
                    "thumbnail_url": None,
                    "reference_status": "ACTIVE",
                }
            )
        return result

    async def video_counts(self, shot_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not shot_ids:
            return {}
        rows = (
            await self.session.execute(
                select(VideoSegment.shot_id, func.count(VideoSegment.id))
                .where(
                    VideoSegment.shot_id.in_(shot_ids),
                    VideoSegment.status == "SUCCEEDED",
                    VideoSegment.deleted_at.is_(None),
                )
                .group_by(VideoSegment.shot_id)
            )
        ).all()
        return {shot_id: int(total) for shot_id, total in rows}

    async def episode_owned(self, episode_id: uuid.UUID, user_id: uuid.UUID) -> Episode | None:
        return await self.session.scalar(
            select(Episode)
            .join(Script, Script.id == Episode.script_id)
            .join(Project, Project.id == Episode.project_id)
            .where(
                Episode.id == episode_id,
                Project.user_id == user_id,
                Episode.deleted_at.is_(None),
                Script.deleted_at.is_(None),
                Project.deleted_at.is_(None),
            )
        )

    async def asset_version_owned(
        self,
        asset_version_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> tuple[AssetVersion, Asset] | None:
        row = (
            await self.session.execute(
                select(AssetVersion, Asset)
                .join(Asset, Asset.id == AssetVersion.asset_id)
                .join(Project, Project.id == Asset.project_id)
                .where(
                    AssetVersion.id == asset_version_id,
                    Asset.deleted_at.is_(None),
                    Project.id == Asset.project_id,
                    Project.user_id == user_id,
                    Project.deleted_at.is_(None),
                )
            )
        ).first()
        return (row[0], row[1]) if row else None

    async def commit(self) -> None:
        await self.session.commit()

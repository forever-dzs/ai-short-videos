"""Asset 查询与引用统计。"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.asset import Asset, AssetVersion, ShotAssetRelation
from app.db.models.episode import Episode
from app.db.models.media import MediaObject
from app.db.models.project import Project
from app.db.models.script import Script
from app.db.models.shot import Shot


class AssetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_owned(
        self,
        asset_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        include_deleted: bool = False,
        for_update: bool = False,
    ) -> Asset | None:
        stmt = (
            select(Asset)
            .join(Project, Project.id == Asset.project_id)
            .where(Asset.id == asset_id, Project.user_id == user_id)
        )
        if not include_deleted:
            stmt = stmt.where(Asset.deleted_at.is_(None), Project.deleted_at.is_(None))
        if for_update:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt.execution_options(populate_existing=True))

    async def list(
        self,
        *,
        user_id: uuid.UUID,
        asset_type: str | None,
        project_id: uuid.UUID | None,
        script_id: uuid.UUID | None,
        shot_id: uuid.UUID | None,
        keyword: str | None,
        has_image: bool,
        offset: int,
        limit: int,
    ) -> tuple[list[Asset], int]:
        filters = [Asset.user_id == user_id, Asset.deleted_at.is_(None)]
        if asset_type:
            filters.append(Asset.asset_type == asset_type)
        if project_id:
            filters.append(Asset.project_id == project_id)
        if script_id:
            filters.append(Asset.source_script_id == script_id)
        if keyword:
            filters.append(Asset.name.ilike(f"%{keyword.strip()}%"))
        if shot_id:
            filters.append(
                Asset.id.in_(
                    select(ShotAssetRelation.asset_id).where(ShotAssetRelation.shot_id == shot_id)
                )
            )
        if has_image:
            filters.append(
                Asset.id.in_(
                    select(AssetVersion.asset_id)
                    .join(MediaObject, MediaObject.id == AssetVersion.media_object_id)
                    .where(
                        AssetVersion.media_object_id.is_not(None),
                        MediaObject.status == "READY",
                    )
                    .distinct()
                )
            )
        rows = list(
            (
                await self.session.scalars(
                    select(Asset)
                    .where(*filters)
                    .order_by(Asset.updated_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(select(func.count()).select_from(Asset).where(*filters))
        return rows, int(total or 0)

    async def current_versions(
        self,
        assets: list[Asset],
    ) -> dict[uuid.UUID, AssetVersion]:
        if not assets:
            return {}
        rows = list(
            (
                await self.session.scalars(
                    select(AssetVersion).where(
                        AssetVersion.asset_id.in_([asset.id for asset in assets])
                    )
                )
            ).all()
        )
        lookup = {(row.asset_id, row.version_no): row for row in rows}
        return {
            asset.id: lookup[(asset.id, asset.current_version)]
            for asset in assets
            if (asset.id, asset.current_version) in lookup
        }

    async def versions(
        self,
        asset_id: uuid.UUID,
        *,
        offset: int,
        limit: int,
    ) -> tuple[list[AssetVersion], int]:
        rows = list(
            (
                await self.session.scalars(
                    select(AssetVersion)
                    .where(AssetVersion.asset_id == asset_id)
                    .order_by(AssetVersion.version_no.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(
            select(func.count()).select_from(AssetVersion).where(AssetVersion.asset_id == asset_id)
        )
        return rows, int(total or 0)

    async def latest_image_versions(
        self,
        assets: list[Asset],
    ) -> dict[uuid.UUID, AssetVersion]:
        if not assets:
            return {}
        rows = list(
            (
                await self.session.scalars(
                    select(AssetVersion)
                    .where(
                        AssetVersion.asset_id.in_([asset.id for asset in assets]),
                        AssetVersion.media_object_id.is_not(None),
                    )
                    .order_by(AssetVersion.asset_id.asc(), AssetVersion.version_no.desc())
                )
            ).all()
        )
        result: dict[uuid.UUID, AssetVersion] = {}
        for row in rows:
            result.setdefault(row.asset_id, row)
        return result

    async def reference_counts(self, asset_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not asset_ids:
            return {}
        rows = (
            await self.session.execute(
                select(ShotAssetRelation.asset_id, func.count(ShotAssetRelation.id))
                .where(ShotAssetRelation.asset_id.in_(asset_ids))
                .group_by(ShotAssetRelation.asset_id)
            )
        ).all()
        return {asset_id: int(total) for asset_id, total in rows}

    async def script_titles(self, script_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
        if not script_ids:
            return {}
        rows = (
            await self.session.execute(
                select(Script.id, Script.title).where(Script.id.in_(script_ids))
            )
        ).all()
        return dict(rows)

    async def references(self, asset_id: uuid.UUID) -> list[dict]:
        rows = (
            await self.session.execute(
                select(
                    ShotAssetRelation.shot_id,
                    Shot.episode_id,
                    Episode.episode_no,
                    Shot.shot_no,
                    ShotAssetRelation.asset_version_id,
                )
                .join(Shot, Shot.id == ShotAssetRelation.shot_id)
                .join(Episode, Episode.id == Shot.episode_id)
                .where(ShotAssetRelation.asset_id == asset_id)
                .order_by(Episode.episode_no.asc(), Shot.shot_no.asc())
            )
        ).all()
        return [
            {
                "shot_id": row.shot_id,
                "episode_id": row.episode_id,
                "episode_no": row.episode_no,
                "shot_no": row.shot_no,
                "asset_version_id": row.asset_version_id,
            }
            for row in rows
        ]

    async def commit(self) -> None:
        await self.session.commit()

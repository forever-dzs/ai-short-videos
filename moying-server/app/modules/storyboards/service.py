"""分镜查询、编辑、Prompt 修订、版本与资产关系。"""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.common import DeleteResult, RestoreResult
from app.core.config import Settings
from app.core.constants import DeleteStatus, RestoreStatus, ReviewStatus, ShotStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import ConflictError, ResourceNotFound, ValidationFailure
from app.db.models.asset import Asset, AssetVersion, ShotAssetRelation
from app.db.models.deletion import DeletionBatch
from app.db.models.episode import Episode
from app.db.models.media import MediaObject
from app.db.models.project import Project
from app.db.models.shot import Shot, ShotVersion
from app.media.aigc_label_service import AIGCLabelService
from app.media.storage import StorageService, build_storage_service
from app.media.video_prompts import compose_video_prompt
from app.modules.storyboards.repository import StoryboardRepository
from app.modules.storyboards.schemas import (
    BindShotAssetsRequest,
    ShotAssetRefOut,
    ShotDetailOut,
    ShotOut,
    ShotVersionOut,
    UpdateShotPromptRequest,
    UpdateShotRequest,
)
from app.realtime.event_bus import RedisEventBus
from app.utils.datetime import ensure_utc, utc_now
from app.utils.json import canonical_json, sha256_text


class StoryboardService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        event_bus: RedisEventBus | None = None,
        storage: StorageService | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.event_bus = event_bus
        self.storage = storage or build_storage_service(settings)
        self.repository = StoryboardRepository(session)

    async def list(
        self,
        *,
        episode_id: uuid.UUID,
        user_id: uuid.UUID,
        offset: int,
        limit: int,
    ) -> tuple[list[ShotOut], int]:
        if await self.repository.episode_owned(episode_id, user_id) is None:
            raise ResourceNotFound("剧集不存在")
        shots, total = await self.repository.list_for_episode(
            episode_id,
            offset=offset,
            limit=limit,
        )
        return (await self._assemble(shots))[0], total

    async def detail(self, shot_id: uuid.UUID, user_id: uuid.UUID) -> ShotDetailOut:
        shot = await self.repository.get_owned_shot(shot_id, user_id)
        if shot is None:
            raise ResourceNotFound("分镜不存在")
        items, versions = await self._assemble([shot])
        current = versions.get(shot.id)
        if current is None:
            raise ResourceNotFound("分镜当前版本不存在")
        history = await self.repository.versions_for_shot(shot.id)
        return ShotDetailOut(
            shot=items[0],
            version=self._version_out(current),
            video_prompt_preview=self._video_prompt_preview(current, items[0].assets),
            review_history=[self._version_out(item) for item in history],
        )

    async def update(
        self,
        *,
        shot_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: UpdateShotRequest,
    ) -> ShotDetailOut:
        shot = await self.repository.get_owned_shot(shot_id, user_id, for_update=True)
        if shot is None:
            raise ResourceNotFound("分镜不存在")
        if shot.current_version != payload.base_version:
            raise ConflictError(
                "分镜已在其他位置更新",
                ErrorCode.VERSION_CONFLICT,
                details={"current_version": shot.current_version},
            )
        current = await self.repository.current_versions([shot])
        current_version = current.get(shot.id)
        if current_version is None:
            raise ResourceNotFound("分镜当前版本不存在")
        version_no = shot.current_version + 1
        content_json = payload.model_dump(mode="json", exclude={"base_version"})
        version = ShotVersion(
            shot_id=shot.id,
            version_no=version_no,
            scene_description=payload.scene_description,
            dialogue=payload.dialogue,
            camera_movement=payload.camera_movement,
            image_prompt=payload.image_prompt,
            video_prompt=payload.video_prompt,
            video_prompt_override=payload.video_prompt,
            duration_sec=payload.duration_sec,
            shot_size=payload.shot_size,
            review_status=ReviewStatus.PENDING.value,
            source_episode_version_id=current_version.source_episode_version_id,
            content_hash=sha256_text(canonical_json(content_json)),
            created_by=user_id,
        )
        self.session.add(version)
        await self.session.flush()
        await self._copy_asset_relations(
            source_version_id=current_version.id,
            target_version_id=version.id,
            shot_id=shot.id,
        )
        shot.current_version = version_no
        shot.status = ShotStatus.READY.value
        await self.repository.commit()
        return await self.detail(shot.id, user_id)

    async def update_prompt(
        self,
        *,
        shot_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: UpdateShotPromptRequest,
    ) -> ShotDetailOut:
        shot = await self.repository.get_owned_shot(shot_id, user_id, for_update=True)
        if shot is None:
            raise ResourceNotFound("分镜不存在")
        if shot.current_version != payload.base_version:
            raise ConflictError(
                "分镜已在其他位置更新",
                ErrorCode.VERSION_CONFLICT,
                details={"current_version": shot.current_version},
            )
        current = (await self.repository.current_versions([shot])).get(shot.id)
        if current is None:
            raise ResourceNotFound("分镜当前版本不存在")
        selected_reference_ids: set[uuid.UUID] | None = None
        image_reference_ids: set[uuid.UUID] | None = None
        if payload.reference_asset_version_ids is not None:
            image_reference_ids = await self._image_reference_version_ids(current.id)
            selected_reference_ids = set(payload.reference_asset_version_ids)
            invalid_ids = selected_reference_ids - image_reference_ids
            if invalid_ids:
                raise ValidationFailure(
                    "存在不可用于提示词参考的资产版本",
                    details={"asset_version_ids": [str(item) for item in sorted(invalid_ids)]},
                )
        version_no = shot.current_version + 1
        version = ShotVersion(
            shot_id=shot.id,
            version_no=version_no,
            scene_description=current.scene_description,
            dialogue=current.dialogue,
            camera_movement=current.camera_movement,
            image_prompt=payload.image_prompt,
            video_prompt=current.video_prompt,
            video_prompt_override=None if payload.use_default else payload.video_prompt,
            duration_sec=current.duration_sec,
            shot_size=current.shot_size,
            review_status=ReviewStatus.PENDING.value,
            source_episode_version_id=current.source_episode_version_id,
            content_hash="",
            created_by=user_id,
        )
        version.content_hash = sha256_text(
            canonical_json(
                {
                    "scene_description": version.scene_description,
                    "dialogue": version.dialogue,
                    "camera_movement": version.camera_movement,
                    "image_prompt": version.image_prompt,
                    "video_prompt": version.video_prompt,
                    "video_prompt_override": version.video_prompt_override,
                    "duration_sec": str(version.duration_sec),
                    "shot_size": version.shot_size,
                }
            )
        )
        self.session.add(version)
        await self.session.flush()
        await self._copy_asset_relations(
            source_version_id=current.id,
            target_version_id=version.id,
            shot_id=shot.id,
            selected_reference_ids=selected_reference_ids,
            image_reference_ids=image_reference_ids,
        )
        shot.current_version = version_no
        await self.repository.commit()
        return await self.detail(shot.id, user_id)

    async def bind_assets(
        self,
        *,
        shot_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: BindShotAssetsRequest,
    ) -> ShotDetailOut:
        shot = await self.repository.get_owned_shot(shot_id, user_id, for_update=True)
        if shot is None:
            raise ResourceNotFound("分镜不存在")
        if shot.current_version != payload.base_version:
            raise ConflictError(
                "分镜已在其他位置更新",
                ErrorCode.VERSION_CONFLICT,
                details={"current_version": shot.current_version},
            )
        current = (await self.repository.current_versions([shot])).get(shot.id)
        if current is None:
            raise ResourceNotFound("分镜当前版本不存在")
        episode = await self.session.get(Episode, shot.episode_id)
        if episode is None:
            raise ResourceNotFound("剧集不存在")

        requested_ids = set(payload.asset_ids)
        if len(requested_ids) != len(payload.asset_ids):
            raise ValidationFailure("引用资产不能重复")
        existing_asset_ids = set(
            (
                await self.session.scalars(
                    select(ShotAssetRelation.asset_id).where(
                        ShotAssetRelation.shot_version_id == current.id
                    )
                )
            ).all()
        )
        already_bound = requested_ids & existing_asset_ids
        if already_bound:
            raise ConflictError(
                "部分资产已绑定到当前分镜",
                ErrorCode.VERSION_CONFLICT,
                details={"asset_ids": [str(item) for item in sorted(already_bound)]},
            )

        rows = (
            await self.session.execute(
                select(Asset, AssetVersion, MediaObject)
                .join(AssetVersion, AssetVersion.asset_id == Asset.id)
                .outerjoin(
                    MediaObject,
                    MediaObject.id == AssetVersion.media_object_id,
                )
                .where(
                    Asset.id.in_(requested_ids),
                    Asset.user_id == user_id,
                    Asset.project_id == shot.project_id,
                    Asset.source_script_id == episode.script_id,
                    Asset.deleted_at.is_(None),
                    MediaObject.deleted_at.is_(None),
                )
                .order_by(Asset.id.asc(), AssetVersion.version_no.desc())
            )
        ).all()
        selected_versions: dict[uuid.UUID, tuple[Asset, AssetVersion]] = {}
        for asset, version, media in rows:
            if asset.id in selected_versions or not AIGCLabelService.is_downloadable(media):
                continue
            selected_versions[asset.id] = (asset, version)
        missing_ids = requested_ids - set(selected_versions)
        if missing_ids:
            raise ValidationFailure(
                "部分资产没有可用图片或不属于当前剧本",
                details={"asset_ids": [str(item) for item in sorted(missing_ids)]},
            )

        version_no = shot.current_version + 1
        new_version = ShotVersion(
            shot_id=shot.id,
            version_no=version_no,
            scene_description=current.scene_description,
            dialogue=current.dialogue,
            camera_movement=current.camera_movement,
            image_prompt=current.image_prompt,
            video_prompt=current.video_prompt,
            video_prompt_override=current.video_prompt_override,
            duration_sec=current.duration_sec,
            shot_size=current.shot_size,
            review_status=current.review_status,
            source_episode_version_id=current.source_episode_version_id,
            content_hash=current.content_hash,
            created_by=user_id,
        )
        self.session.add(new_version)
        await self.session.flush()
        await self._copy_asset_relations(
            source_version_id=current.id,
            target_version_id=new_version.id,
            shot_id=shot.id,
        )
        for asset_id in payload.asset_ids:
            asset, version = selected_versions[asset_id]
            self.session.add(
                ShotAssetRelation(
                    shot_id=shot.id,
                    shot_version_id=new_version.id,
                    asset_id=asset.id,
                    asset_version_id=version.id,
                    relation_type=asset.asset_type,
                    relation_source="REFERENCE",
                    prompt_reference_enabled=True,
                )
            )
        shot.current_version = version_no
        await self.repository.commit()
        return await self.detail(shot.id, user_id)

    async def delete(self, shot_id: uuid.UUID, user_id: uuid.UUID) -> DeleteResult:
        shot = await self.repository.get_owned_shot(shot_id, user_id, for_update=True)
        if shot is None:
            raise ResourceNotFound("分镜不存在")
        now = utc_now()
        batch_id = uuid.uuid4()
        shot.deleted_at = now
        shot.deleted_by = user_id
        shot.deletion_batch_id = batch_id
        shot.purge_after = now + timedelta(days=self.settings.soft_delete_retention_days)
        await self.repository.commit()
        return DeleteResult(
            resource_type="SHOT",
            resource_id=shot.id,
            status=DeleteStatus.DELETED,
            message="分镜已软删除",
            deletion_batch_id=batch_id,
        )

    async def restore(self, shot_id: uuid.UUID, user_id: uuid.UUID) -> RestoreResult:
        shot = await self.repository.get_owned_shot(
            shot_id,
            user_id,
            include_deleted=True,
            for_update=True,
        )
        if shot is None:
            raise ResourceNotFound("分镜不存在")
        now = utc_now()
        if shot.purge_after and ensure_utc(shot.purge_after) <= now:
            raise ConflictError("分镜已超过恢复保留期", ErrorCode.RESTORE_CONFLICT)
        parent = await self.session.scalar(
            select(Episode)
            .join(Project, Project.id == Episode.project_id)
            .where(
                Episode.id == shot.episode_id,
                Episode.deleted_at.is_(None),
                Project.deleted_at.is_(None),
                Project.user_id == user_id,
            )
        )
        if parent is None:
            raise ConflictError("父剧集不可用", ErrorCode.RESTORE_CONFLICT)
        batch_id = shot.deletion_batch_id
        shot.deleted_at = None
        shot.deleted_by = None
        shot.deletion_batch_id = None
        shot.purge_after = None
        try:
            await self.session.flush()
        except Exception as exc:
            raise ConflictError(
                "恢复时发生唯一键冲突",
                ErrorCode.RESTORE_CONFLICT,
            ) from exc
        if batch_id:
            batch = await self.session.get(DeletionBatch, batch_id)
            if batch is not None:
                batch.status = "RESTORED"
                batch.result_payload = {
                    **batch.result_payload,
                    "restored_at": now.isoformat(),
                }
        await self.session.commit()
        return RestoreResult(
            resource_type="SHOT",
            resource_id=shot.id,
            status=RestoreStatus.RESTORED,
            restored_at=now,
            message="分镜已恢复",
        )

    async def _assemble(
        self,
        shots: list[Shot],
    ) -> tuple[list[ShotOut], dict[uuid.UUID, ShotVersion]]:
        versions = await self.repository.current_versions(shots)
        relations = await self.repository.relations([version.id for version in versions.values()])
        relations = await self._decorate_relations(relations)
        video_counts = await self.repository.video_counts([shot.id for shot in shots])
        items: list[ShotOut] = []
        for shot in shots:
            version = versions.get(shot.id)
            if version is None:
                continue
            count = video_counts.get(shot.id, 0)
            items.append(
                ShotOut(
                    id=shot.id,
                    project_id=shot.project_id,
                    episode_id=shot.episode_id,
                    shot_no=shot.shot_no,
                    title=shot.title,
                    status=shot.status,
                    current_version=shot.current_version,
                    current_version_id=version.id,
                    scene_description=version.scene_description,
                    dialogue=version.dialogue,
                    camera_movement=version.camera_movement,
                    image_prompt=version.image_prompt,
                    video_prompt=version.video_prompt,
                    duration_sec=float(version.duration_sec),
                    shot_size=version.shot_size,
                    review_status=version.review_status,
                    has_video=count > 0,
                    video_count=count,
                    assets=[ShotAssetRefOut(**asset) for asset in relations.get(shot.id, [])],
                    created_at=shot.created_at,
                    updated_at=shot.updated_at,
                )
            )
        return items, versions

    @staticmethod
    def _video_prompt_preview(
        version: ShotVersion,
        assets: list[ShotAssetRefOut],
    ) -> str:
        reference_assets = [
            asset.model_dump()
            for asset in assets
            if asset.reference_status == "ACTIVE"
            and asset.thumbnail_url
            and asset.prompt_reference_enabled
        ]
        return compose_video_prompt(
            custom_prompt=version.video_prompt_override,
            video_prompt=version.video_prompt,
            scene_description=version.scene_description,
            dialogue=version.dialogue,
            camera_movement=version.camera_movement,
            shot_size=version.shot_size,
            reference_assets=reference_assets,
        )

    async def _copy_asset_relations(
        self,
        *,
        source_version_id: uuid.UUID,
        target_version_id: uuid.UUID,
        shot_id: uuid.UUID,
        selected_reference_ids: set[uuid.UUID] | None = None,
        image_reference_ids: set[uuid.UUID] | None = None,
    ) -> None:
        rows = list(
            (
                await self.session.scalars(
                    select(ShotAssetRelation)
                    .where(ShotAssetRelation.shot_version_id == source_version_id)
                    .order_by(ShotAssetRelation.created_at.asc())
                )
            ).all()
        )
        for row in rows:
            self.session.add(
                ShotAssetRelation(
                    shot_id=shot_id,
                    shot_version_id=target_version_id,
                    asset_id=row.asset_id,
                    asset_version_id=row.asset_version_id,
                    relation_type=row.relation_type,
                    relation_source=row.relation_source,
                    prompt_reference_enabled=(
                        row.asset_version_id in selected_reference_ids
                        if selected_reference_ids is not None
                        and image_reference_ids is not None
                        and row.asset_version_id in image_reference_ids
                        else row.prompt_reference_enabled
                    ),
                )
            )

    async def _image_reference_version_ids(
        self,
        shot_version_id: uuid.UUID,
    ) -> set[uuid.UUID]:
        relations = await self.repository.relations([shot_version_id])
        relations = await self._decorate_relations(relations)
        return {
            item["asset_version_id"]
            for items in relations.values()
            for item in items
            if item.get("reference_status") == "ACTIVE" and item.get("thumbnail_url")
        }

    async def _decorate_relations(
        self,
        relations: dict[uuid.UUID, list[dict]],
    ) -> dict[uuid.UUID, list[dict]]:
        media_ids = [
            item["media_object_id"]
            for items in relations.values()
            for item in items
            if item.get("media_object_id") is not None
        ]
        media_by_id = {
            row.id: row
            for row in (
                await self.session.scalars(select(MediaObject).where(MediaObject.id.in_(media_ids)))
            ).all()
        }
        for items in relations.values():
            for item in items:
                media_id = item.pop("media_object_id", None)
                asset_deleted = item.pop("asset_deleted_at", None) is not None
                media = media_by_id.get(media_id)
                if asset_deleted:
                    item["reference_status"] = "ASSET_DELETED"
                elif media_id is None:
                    item["reference_status"] = "NO_IMAGE"
                elif not AIGCLabelService.is_downloadable(media):
                    item["reference_status"] = "MEDIA_UNAVAILABLE"
                else:
                    item["reference_status"] = "ACTIVE"
                if not AIGCLabelService.is_downloadable(media):
                    continue
                try:
                    item["thumbnail_url"] = self.storage.presign_download(media.storage_key).url
                except Exception:
                    item["thumbnail_url"] = None
        return relations

    @staticmethod
    def _version_out(version: ShotVersion) -> ShotVersionOut:
        return ShotVersionOut(
            id=version.id,
            shot_id=version.shot_id,
            version=version.version_no,
            scene_description=version.scene_description,
            dialogue=version.dialogue,
            camera_movement=version.camera_movement,
            image_prompt=version.image_prompt,
            video_prompt=version.video_prompt,
            video_prompt_override=version.video_prompt_override,
            duration_sec=float(version.duration_sec),
            shot_size=version.shot_size,
            review_status=version.review_status,
            source_episode_version_id=version.source_episode_version_id,
            content_hash=version.content_hash,
            created_at=version.created_at,
        )

"""Asset 业务规则、版本、引用与删除保护。"""

from __future__ import annotations

import asyncio
import csv
import io
import uuid
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.common import DeleteResult, RestoreResult
from app.core.config import Settings
from app.core.constants import AssetStatus, DeleteStatus, MediaObjectStatus, RestoreStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError, ConflictError, ResourceNotFound
from app.core.logging import get_logger
from app.core.permissions import get_owned_project_or_404
from app.db.models.asset import Asset, AssetVersion, ShotAssetRelation
from app.db.models.media import MediaObject
from app.db.models.project import Project
from app.db.models.script import Script
from app.media.aigc_label_service import AIGCLabelService
from app.media.reference_service import MediaReferenceService
from app.media.storage import StorageService, build_storage_service
from app.modules.assets.repository import AssetRepository
from app.modules.assets.schemas import (
    AssetCreate,
    AssetImageDeleteBatchOut,
    AssetImageDeleteItemOut,
    AssetImageDeleteSummary,
    AssetImageUploadCreate,
    AssetImageUploadTicket,
    AssetOut,
    AssetReferenceOut,
    AssetUpdate,
    AssetVersionOut,
    CompleteAssetImageUpload,
)
from app.utils.datetime import ensure_utc, utc_now
from app.utils.file_validation import (
    check_checksum,
    validate_declared_image,
    validate_image_bytes,
)

logger = get_logger(__name__)


class AssetService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        storage: StorageService | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.repository = AssetRepository(session)
        self.storage = storage or build_storage_service(settings)

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        payload: AssetCreate,
        commit: bool = True,
    ) -> AssetOut:
        project = await get_owned_project_or_404(self.session, user_id, payload.project_id)
        if payload.source_script_id:
            script = await self.session.scalar(
                select(Script.id).where(
                    Script.id == payload.source_script_id,
                    Script.project_id == project.id,
                    Script.deleted_at.is_(None),
                )
            )
            if script is None:
                raise ResourceNotFound("来源剧本不存在")
        asset = Asset(
            user_id=user_id,
            project_id=payload.project_id,
            source_script_id=payload.source_script_id,
            asset_type=payload.asset_type.value,
            name=payload.name.strip(),
            description=(payload.description or "").strip() or None,
            status=AssetStatus.ACTIVE.value,
            current_version=1,
        )
        self.session.add(asset)
        await self.session.flush()
        self.session.add(
            AssetVersion(
                asset_id=asset.id,
                version_no=1,
                prompt=payload.prompt,
                metadata_=payload.metadata,
            )
        )
        if commit:
            await self.repository.commit()
        else:
            await self.session.flush()
        return (await self._assemble([asset]))[0]

    async def begin_image_upload(
        self,
        *,
        user_id: uuid.UUID,
        payload: AssetImageUploadCreate,
    ) -> AssetImageUploadTicket:
        project = await get_owned_project_or_404(self.session, user_id, payload.project_id)
        source_script_id = payload.source_script_id
        if source_script_id is not None:
            script_exists = await self.session.scalar(
                select(Script.id).where(
                    Script.id == source_script_id,
                    Script.project_id == project.id,
                    Script.deleted_at.is_(None),
                )
            )
            if script_exists is None:
                raise ResourceNotFound("来源剧本不存在")
        else:
            source_script_id = await self.session.scalar(
                select(Script.id)
                .where(
                    Script.project_id == project.id,
                    Script.deleted_at.is_(None),
                )
                .order_by(Script.created_at.desc())
                .limit(1)
            )

        max_bytes = self.settings.asset_image_upload_max_size_mb * 1024 * 1024
        safe_name, _suffix, canonical_type = validate_declared_image(
            filename=payload.filename,
            content_type=payload.content_type,
            size_bytes=payload.size_bytes,
            max_size_bytes=max_bytes,
        )
        await asyncio.to_thread(self.storage.ensure_bucket)
        storage_key = self.storage.build_storage_key(
            user_id,
            "ASSET_IMAGE",
            safe_name,
        )
        media = MediaObject(
            user_id=user_id,
            project_id=project.id,
            bucket=self.storage.bucket,
            storage_key=storage_key,
            original_filename=safe_name,
            mime_type=canonical_type,
            size_bytes=payload.size_bytes,
            media_type="IMAGE",
            status=MediaObjectStatus.UPLOADING.value,
            aigc_label_required=False,
        )
        self.session.add(media)
        await self.session.flush()

        asset = Asset(
            user_id=user_id,
            project_id=project.id,
            source_script_id=source_script_id,
            asset_type=payload.asset_type.value,
            name=payload.name.strip(),
            description=(payload.description or "").strip() or None,
            status=AssetStatus.ACTIVE.value,
            current_version=1,
        )
        self.session.add(asset)
        await self.session.flush()
        version = AssetVersion(
            asset_id=asset.id,
            version_no=1,
            metadata_={
                **payload.metadata,
                "source": "USER_UPLOAD",
                "original_filename": safe_name,
                "mime_type": canonical_type,
                "size_bytes": payload.size_bytes,
            },
            media_object_id=media.id,
        )
        self.session.add(version)
        await self.session.flush()
        presigned = await asyncio.to_thread(
            self.storage.presign_upload,
            storage_key,
            content_type=canonical_type,
        )
        return AssetImageUploadTicket(
            asset_id=asset.id,
            asset_version_id=version.id,
            media_object_id=media.id,
            upload_url=presigned.url,
            upload_method=presigned.method,
            upload_headers=presigned.headers,
            expires_at=presigned.expires_at,
        )

    async def complete_image_upload(
        self,
        *,
        asset_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: CompleteAssetImageUpload,
    ) -> AssetOut:
        asset = await self.repository.get_owned(asset_id, user_id, for_update=True)
        if asset is None:
            raise ResourceNotFound("资产不存在")
        version = await self.session.scalar(
            select(AssetVersion).where(
                AssetVersion.asset_id == asset.id,
                AssetVersion.media_object_id == payload.media_object_id,
            )
        )
        if version is None:
            raise ResourceNotFound("资产图片上传记录不存在")
        media = await self.session.get(MediaObject, payload.media_object_id)
        if media is None or media.user_id != user_id or media.project_id != asset.project_id:
            raise ResourceNotFound("资产图片媒体对象不存在")
        if media.status == MediaObjectStatus.READY.value:
            return (await self._assemble([asset]))[0]
        if media.status != MediaObjectStatus.UPLOADING.value:
            raise ConflictError(
                "资产图片上传状态不可完成",
                ErrorCode.RESOURCE_STATE_CONFLICT,
            )

        max_bytes = self.settings.asset_image_upload_max_size_mb * 1024 * 1024
        expected_size = payload.size_bytes or media.size_bytes
        metadata = await asyncio.to_thread(
            self.storage.validate_head,
            media.storage_key,
            expected_size=expected_size,
            max_size_bytes=max_bytes,
        )
        _safe_name, suffix, declared_type = validate_declared_image(
            filename=media.original_filename or "",
            content_type=payload.content_type or media.mime_type,
            size_bytes=expected_size,
            max_size_bytes=max_bytes,
        )
        actual_type = (metadata.content_type or "").split(";", 1)[0].strip().lower()
        if actual_type and actual_type != declared_type:
            raise AppError(
                422,
                ErrorCode.FILE_VALIDATION_FAILED,
                "对象存储中的图片 MIME 与声明不一致",
                details={"declared": declared_type, "actual": actual_type},
            )
        data = await asyncio.to_thread(
            self.storage.read_bytes,
            media.storage_key,
            max_size_bytes=max_bytes,
        )
        if len(data) > max_bytes:
            raise AppError(
                422,
                ErrorCode.FILE_VALIDATION_FAILED,
                f"每张图片不能超过 {self.settings.asset_image_upload_max_size_mb}MB",
            )
        validate_image_bytes(data, suffix)
        checksum = check_checksum(data, payload.checksum or media.sha256)
        media.mime_type = declared_type
        media.size_bytes = len(data)
        media.sha256 = checksum
        media.status = MediaObjectStatus.READY.value
        await AIGCLabelService(self.session).mark_not_applicable(
            media,
            policy_version="user-upload-v1",
            reason="USER_UPLOAD_ASSET_IMAGE",
        )
        asset.updated_at = utc_now()
        await self.session.flush()
        return (await self._assemble([asset]))[0]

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
    ) -> tuple[list[AssetOut], int]:
        rows, total = await self.repository.list(
            user_id=user_id,
            asset_type=asset_type,
            project_id=project_id,
            script_id=script_id,
            shot_id=shot_id,
            keyword=keyword,
            has_image=has_image,
            offset=offset,
            limit=limit,
        )
        return await self._assemble(rows), total

    async def get(self, asset_id: uuid.UUID, user_id: uuid.UUID) -> AssetOut:
        asset = await self.repository.get_owned(asset_id, user_id)
        if asset is None:
            raise ResourceNotFound("资产不存在")
        return (await self._assemble([asset]))[0]

    async def update(
        self,
        *,
        asset_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: AssetUpdate,
    ) -> AssetOut:
        asset = await self.repository.get_owned(asset_id, user_id, for_update=True)
        if asset is None:
            raise ResourceNotFound("资产不存在")
        if payload.name is not None:
            asset.name = payload.name.strip()
        if payload.description is not None:
            asset.description = payload.description.strip() or None
        await self.repository.commit()
        return (await self._assemble([asset]))[0]

    async def versions(
        self,
        *,
        asset_id: uuid.UUID,
        user_id: uuid.UUID,
        offset: int,
        limit: int,
    ) -> tuple[list[AssetVersionOut], int]:
        asset = await self.repository.get_owned(asset_id, user_id)
        if asset is None:
            raise ResourceNotFound("资产不存在")
        rows, total = await self.repository.versions(
            asset_id,
            offset=offset,
            limit=limit,
        )
        media_by_id = await self._media_by_id(
            [row.media_object_id for row in rows if row.media_object_id]
        )
        return [
            self._version_out(
                row,
                media_by_id.get(row.media_object_id) if row.media_object_id else None,
            )
            for row in rows
        ], total

    async def references(
        self,
        asset_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> list[AssetReferenceOut]:
        asset = await self.repository.get_owned(asset_id, user_id)
        if asset is None:
            raise ResourceNotFound("资产不存在")
        return [AssetReferenceOut(**item) for item in await self.repository.references(asset.id)]

    async def delete(
        self,
        *,
        asset_id: uuid.UUID,
        user_id: uuid.UUID,
        confirm_preserve_references: bool,
    ) -> DeleteResult:
        asset = await self.repository.get_owned(asset_id, user_id, for_update=True)
        if asset is None:
            raise ResourceNotFound("资产不存在")
        references = await self.repository.reference_counts([asset.id])
        reference_count = references.get(asset.id, 0)
        if reference_count and not confirm_preserve_references:
            raise ConflictError(
                "资产仍被分镜引用",
                ErrorCode.ASSET_IN_USE,
                details={"reference_count": reference_count},
            )
        now = utc_now()
        batch_id = uuid.uuid4()
        asset.deleted_at = now
        asset.deleted_by = user_id
        asset.deletion_batch_id = batch_id
        asset.purge_after = now + timedelta(days=self.settings.soft_delete_retention_days)
        await self.repository.commit()
        return DeleteResult(
            resource_type="ASSET",
            resource_id=asset.id,
            status=DeleteStatus.DELETED,
            message="资产已软删除，历史版本和引用保留",
            deletion_batch_id=batch_id,
        )

    async def delete_images(
        self,
        *,
        user_id: uuid.UUID,
        asset_ids: list[uuid.UUID],
        commit: bool = True,
    ) -> tuple[AssetImageDeleteBatchOut, dict[uuid.UUID, str]]:
        assets = list(
            (
                await self.session.scalars(
                    select(Asset)
                    .join(Project, Project.id == Asset.project_id)
                    .where(
                        Asset.id.in_(asset_ids),
                        Asset.user_id == user_id,
                        Asset.deleted_at.is_(None),
                        Project.deleted_at.is_(None),
                    )
                    .with_for_update()
                )
            ).all()
        )
        by_id = {asset.id: asset for asset in assets}
        items: list[AssetImageDeleteItemOut] = []
        media_ids: set[uuid.UUID] = set()
        now = utc_now()

        for asset_id in asset_ids:
            asset = by_id.get(asset_id)
            if asset is None:
                items.append(
                    AssetImageDeleteItemOut(
                        asset_id=asset_id,
                        status="REJECTED",
                        message="资产不存在或已删除",
                    )
                )
                continue
            versions = list(
                (
                    await self.session.scalars(
                        select(AssetVersion)
                        .where(AssetVersion.asset_id == asset.id)
                        .order_by(AssetVersion.version_no.desc())
                    )
                ).all()
            )
            if versions:
                current = next(
                    (
                        version
                        for version in versions
                        if version.version_no == asset.current_version
                    ),
                    versions[0],
                )
                media_ids.update(
                    version.media_object_id
                    for version in versions
                    if version.media_object_id is not None
                )
                await self.session.execute(
                    update(AssetVersion)
                    .where(AssetVersion.asset_id == asset.id)
                    .values(media_object_id=None)
                )
                await self.session.execute(
                    update(ShotAssetRelation)
                    .where(ShotAssetRelation.asset_id == asset.id)
                    .values(
                        asset_version_id=current.id,
                        prompt_reference_enabled=False,
                    )
                )
            asset.status = AssetStatus.ACTIVE.value
            asset.updated_at = now
            items.append(
                AssetImageDeleteItemOut(
                    asset_id=asset.id,
                    status="DELETED",
                    message="资产图片已删除，可重新生成",
                )
            )

        media_files = await self._prepare_image_cleanup(media_ids, now=now)
        result = AssetImageDeleteBatchOut(
            items=items,
            summary=AssetImageDeleteSummary(
                total_count=len(items),
                deleted_count=sum(item.status == "DELETED" for item in items),
                rejected_count=sum(item.status == "REJECTED" for item in items),
                media_deleted=len(media_files),
            ),
        )
        if commit:
            await self.session.commit()
            await self.cleanup_image_storage(media_files)
        return result, media_files

    async def cleanup_image_storage(self, media_files: dict[uuid.UUID, str]) -> int:
        failed = 0
        deleted_ids: set[uuid.UUID] = set()
        for media_id, storage_key in media_files.items():
            try:
                await asyncio.to_thread(self.storage.delete, storage_key)
            except Exception:
                failed += 1
                logger.exception(
                    "asset_image_storage_cleanup_failed",
                    media_object_id=str(media_id),
                    storage_key=storage_key,
                )
            else:
                deleted_ids.add(media_id)
        if deleted_ids:
            await self.session.execute(
                delete(MediaObject).where(
                    MediaObject.id.in_(deleted_ids),
                    MediaObject.status == MediaObjectStatus.DELETE_PENDING.value,
                )
            )
            await self.session.commit()
        return failed

    async def _prepare_image_cleanup(
        self,
        media_ids: set[uuid.UUID],
        *,
        now,
    ) -> dict[uuid.UUID, str]:
        if not media_ids:
            return {}
        references = MediaReferenceService(self.session, self.storage)
        deletable = {
            media_id for media_id in media_ids if await references.reference_count(media_id) == 0
        }
        if not deletable:
            return {}
        media_files = {
            media.id: media.storage_key
            for media in (
                await self.session.scalars(select(MediaObject).where(MediaObject.id.in_(deletable)))
            ).all()
        }
        await self.session.execute(
            update(MediaObject)
            .where(MediaObject.id.in_(deletable))
            .values(
                status=MediaObjectStatus.DELETE_PENDING.value,
                deleted_at=now,
            )
        )
        return media_files

    async def restore(self, asset_id: uuid.UUID, user_id: uuid.UUID) -> RestoreResult:
        asset = await self.repository.get_owned(
            asset_id,
            user_id,
            include_deleted=True,
            for_update=True,
        )
        if asset is None:
            raise ResourceNotFound("资产不存在")
        now = utc_now()
        if asset.purge_after and ensure_utc(asset.purge_after) <= now:
            raise ConflictError("资产已超过恢复保留期", ErrorCode.RESTORE_CONFLICT)
        project = await self.session.scalar(
            select(Project).where(
                Project.id == asset.project_id,
                Project.deleted_at.is_(None),
            )
        )
        if project is None:
            raise ConflictError("父项目不可用", ErrorCode.RESTORE_CONFLICT)
        asset.deleted_at = None
        asset.deleted_by = None
        asset.deletion_batch_id = None
        asset.purge_after = None
        await self.repository.commit()
        return RestoreResult(
            resource_type="ASSET",
            resource_id=asset.id,
            status=RestoreStatus.RESTORED,
            restored_at=now,
            message="资产已恢复",
        )

    async def export_csv(
        self,
        *,
        user_id: uuid.UUID,
        asset_type: str | None,
        project_id: uuid.UUID | None,
        script_id: uuid.UUID | None,
        shot_id: uuid.UUID | None,
        keyword: str | None,
    ) -> bytes:
        rows, _ = await self.repository.list(
            user_id=user_id,
            asset_type=asset_type,
            project_id=project_id,
            script_id=script_id,
            shot_id=shot_id,
            keyword=keyword,
            has_image=False,
            offset=0,
            limit=self.settings.asset_export_max_rows + 1,
        )
        if len(rows) > self.settings.asset_export_max_rows:
            from app.core.exceptions import AppError

            raise AppError(
                413,
                "EXPORT_LIMIT_EXCEEDED",
                "资产导出超过行数限制",
            )
        project_ids = sorted({row.project_id for row in rows})
        projects = (
            (
                await self.session.execute(
                    select(Project.id, Project.name).where(Project.id.in_(project_ids))
                )
            ).all()
            if project_ids
            else []
        )
        project_names = dict(projects)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "asset_id",
                "asset_name",
                "asset_type",
                "project_id",
                "project_name",
                "source_script_id",
                "current_version",
                "created_at",
                "updated_at",
            ]
        )
        for row in rows:
            writer.writerow(
                [
                    row.id,
                    row.name,
                    row.asset_type,
                    row.project_id,
                    project_names.get(row.project_id, ""),
                    row.source_script_id or "",
                    row.current_version,
                    row.created_at.isoformat(),
                    row.updated_at.isoformat(),
                ]
            )
        return ("\ufeff" + output.getvalue()).encode("utf-8")

    async def _assemble(self, assets: list[Asset]) -> list[AssetOut]:
        versions = await self.repository.current_versions(assets)
        latest_image_versions = await self.repository.latest_image_versions(assets)
        display_versions = {
            asset.id: (
                versions[asset.id]
                if asset.id in versions and versions[asset.id].media_object_id
                else latest_image_versions.get(asset.id)
            )
            for asset in assets
        }
        media_by_id = await self._media_by_id(
            [
                version.media_object_id
                for asset in assets
                if (version := display_versions.get(asset.id)) is not None
                and version.media_object_id is not None
            ]
        )
        reference_counts = await self.repository.reference_counts([asset.id for asset in assets])
        script_ids = sorted({asset.source_script_id for asset in assets if asset.source_script_id})
        script_titles = await self.repository.script_titles(script_ids)
        return [
            AssetOut(
                id=asset.id,
                project_id=asset.project_id,
                source_script_id=asset.source_script_id,
                script_title=script_titles.get(asset.source_script_id),
                asset_type=asset.asset_type,
                name=asset.name,
                description=asset.description,
                status=asset.status,
                current_version=asset.current_version,
                current_version_id=versions[asset.id].id if asset.id in versions else None,
                thumbnail_url=(
                    self._thumbnail_url(media_by_id.get(display_versions[asset.id].media_object_id))
                    if display_versions.get(asset.id) and display_versions[asset.id].media_object_id
                    else None
                ),
                reference_count=reference_counts.get(asset.id, 0),
                created_at=asset.created_at,
                updated_at=asset.updated_at,
            )
            for asset in assets
        ]

    async def _media_by_id(
        self,
        media_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, MediaObject]:
        if not media_ids:
            return {}
        rows = list(
            (
                await self.session.scalars(select(MediaObject).where(MediaObject.id.in_(media_ids)))
            ).all()
        )
        return {row.id: row for row in rows}

    def _thumbnail_url(self, media: MediaObject | None) -> str | None:
        if media is None or not AIGCLabelService.is_downloadable(media):
            return None
        try:
            return self.storage.presign_download(media.storage_key).url
        except Exception:
            return None

    def _version_out(
        self,
        version: AssetVersion,
        media: MediaObject | None,
    ) -> AssetVersionOut:
        metadata = version.metadata_ or {}
        return AssetVersionOut(
            id=version.id,
            asset_id=version.asset_id,
            version=version.version_no,
            prompt=version.prompt,
            media_object_id=version.media_object_id,
            metadata=metadata,
            generation_job_id=version.generation_job_id,
            thumbnail_url=self._thumbnail_url(media),
            width=metadata.get("width"),
            height=metadata.get("height"),
            created_at=version.created_at,
        )

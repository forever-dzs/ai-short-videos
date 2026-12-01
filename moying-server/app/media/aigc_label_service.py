"""AIGC 标识状态流转和统一下载门禁。"""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import AIGCLabelStatus, MediaObjectStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError, ResourceNotFound
from app.db.models.media import MediaObject
from app.media.storage import StorageService
from app.utils.datetime import utc_now


@dataclass(frozen=True)
class LabelResult:
    """一次标识处理的结果；失败对象仍需持久化以便审计与重试。"""

    media: MediaObject
    succeeded: bool
    derived: bool


class AIGCLabelService:
    """MediaObject 是标识状态唯一权威来源，业务表不得复制标识状态。"""

    def __init__(
        self,
        session: AsyncSession,
        storage: StorageService | None = None,
        labeler: Callable[[bytes, MediaObject], bytes] | None = None,
    ) -> None:
        self.session = session
        self.storage = storage
        self.labeler = labeler or self._default_label_bytes

    async def get_owned(self, media_object_id: uuid.UUID, user_id: uuid.UUID) -> MediaObject:
        media = await self.session.scalar(
            select(MediaObject).where(
                MediaObject.id == media_object_id,
                MediaObject.user_id == user_id,
                MediaObject.deleted_at.is_(None),
            )
        )
        if media is None:
            raise ResourceNotFound("媒体对象不存在")
        return media

    async def store_generated_and_label(
        self,
        *,
        user_id: uuid.UUID,
        project_id: uuid.UUID | None,
        data: bytes,
        mime_type: str,
        media_type: str,
        filename: str,
        aigc_label_required: bool,
        policy_version: str,
        label_context: dict | None = None,
    ) -> LabelResult:
        """
        保存供应商生成的原始对象，并在需要时创建独立标识后对象。

        原始对象不直接绑定业务下载关系；标识失败时返回 FAILED 派生对象，
        让 API 能展示失败状态，同时门禁继续拒绝预览和下载。
        """
        storage = self._require_storage()
        original_key = storage.build_storage_key(user_id, media_type, filename)
        await asyncio.to_thread(
            storage.upload_bytes,
            original_key,
            data,
            content_type=mime_type,
        )
        original = MediaObject(
            user_id=user_id,
            project_id=project_id,
            bucket=storage.bucket,
            storage_key=original_key,
            mime_type=mime_type,
            size_bytes=len(data),
            media_type=media_type,
            status=MediaObjectStatus.READY.value,
            aigc_label_required=aigc_label_required,
            label_status=AIGCLabelStatus.PENDING.value,
        )
        self.session.add(original)
        await self.session.flush()
        if not aigc_label_required:
            await self.mark_not_applicable(
                original,
                policy_version=policy_version,
                reason="MEDIA_TYPE_NOT_APPLICABLE",
            )
            return LabelResult(media=original, succeeded=True, derived=False)
        return await self._create_labeled_derivative(
            original,
            policy_version=policy_version,
            label_context=label_context,
        )

    async def retry_label(
        self,
        failed_media: MediaObject,
        *,
        label_context: dict | None = None,
    ) -> LabelResult:
        """按原策略版本重试；已失败对象保留，不覆盖原始文件或历史结果。"""
        if failed_media.label_status != AIGCLabelStatus.FAILED.value:
            raise AppError(
                409,
                ErrorCode.RESOURCE_STATE_CONFLICT,
                "只有标识失败的媒体可以重试",
            )
        if failed_media.derived_from_media_object_id is None:
            raise AppError(
                409,
                ErrorCode.RESOURCE_STATE_CONFLICT,
                "标识失败对象缺少原始媒体来源",
            )
        original = await self.session.get(
            MediaObject,
            failed_media.derived_from_media_object_id,
        )
        if original is None:
            raise ResourceNotFound("原始媒体不存在")
        if not failed_media.label_policy_version:
            raise AppError(
                409,
                ErrorCode.RESOURCE_STATE_CONFLICT,
                "缺少固化的标识策略版本",
            )
        return await self._create_labeled_derivative(
            original,
            policy_version=failed_media.label_policy_version,
            label_context=label_context,
        )

    async def mark_processing(
        self,
        media: MediaObject,
        *,
        policy_version: str,
    ) -> None:
        if media.status != MediaObjectStatus.READY:
            raise AppError(
                409,
                ErrorCode.RESOURCE_STATE_CONFLICT,
                "媒体尚未就绪，不能执行 AIGC 标识",
            )
        media.label_status = AIGCLabelStatus.PROCESSING.value
        media.label_policy_version = policy_version
        media.label_applied_at = None
        await self.session.flush()

    async def mark_applied(
        self,
        media: MediaObject,
        *,
        policy_version: str,
        payload: dict,
        content_identifier: str | None = None,
        applied_at: datetime | None = None,
    ) -> None:
        media.label_status = AIGCLabelStatus.APPLIED.value
        media.label_policy_version = policy_version
        media.label_payload = payload
        media.label_applied_at = applied_at or utc_now()
        if content_identifier is not None:
            media.content_identifier = content_identifier
        await self.session.flush()

    async def mark_failed(
        self,
        media: MediaObject,
        *,
        policy_version: str,
        error_code: str,
        details: dict | None = None,
    ) -> None:
        media.label_status = AIGCLabelStatus.FAILED.value
        media.label_policy_version = policy_version
        media.label_payload = {
            "error_code": error_code,
            "details": details or {},
            "failed_at": utc_now().isoformat(),
        }
        await self.session.flush()

    async def mark_not_applicable(
        self,
        media: MediaObject,
        *,
        policy_version: str,
        reason: str,
    ) -> None:
        """
        记录“不适用 AIGC 标识”的服务端策略判定。

        该判定只允许用于创建时已固化 aigc_label_required=false 的媒体，避免
        调用方通过修改配置绕过视频标识门禁。
        """
        if media.aigc_label_required:
            raise AppError(
                409,
                ErrorCode.RESOURCE_STATE_CONFLICT,
                "该媒体要求 AIGC 标识，不能标记为不适用",
            )
        media.label_policy_version = policy_version
        media.label_payload = {
            "policy_applicable": False,
            "reason": reason,
            "evaluated_at": utc_now().isoformat(),
        }
        await self.session.flush()

    @staticmethod
    def is_downloadable(media: MediaObject | None) -> bool:
        """
        统一门禁：需要标识的媒体必须 APPLIED 且策略、时间齐全；
        不需要标识的媒体仍必须 READY 并由服务端完成策略判定。
        """
        if media is None or media.status != MediaObjectStatus.READY:
            return False
        if media.aigc_label_required:
            return (
                media.label_status == AIGCLabelStatus.APPLIED
                and media.label_applied_at is not None
                and bool(media.label_policy_version)
            )
        return isinstance(media.label_payload, dict) and bool(
            media.label_payload.get("policy_applicable") is False
        )

    @staticmethod
    def ensure_downloadable(media: MediaObject | None) -> None:
        if not AIGCLabelService.is_downloadable(media):
            raise AppError(
                403,
                ErrorCode.AIGC_LABEL_FAILED,
                "媒体未通过 AIGC 标识校验，禁止下载",
            )

    @staticmethod
    def _default_label_bytes(data: bytes, _original: MediaObject) -> bytes:
        """基础处理器生成独立受控副本；具体显式渲染由后续媒体处理能力扩展。"""
        return data

    def _require_storage(self) -> StorageService:
        if self.storage is None:
            raise RuntimeError("AIGC 标识处理未注入存储服务")
        return self.storage

    async def _create_labeled_derivative(
        self,
        original: MediaObject,
        *,
        policy_version: str,
        label_context: dict | None,
    ) -> LabelResult:
        storage = self._require_storage()
        content_identifier = (
            "moying-aigc-"
            + hashlib.sha256(f"{original.id}:{policy_version}".encode()).hexdigest()[:32]
        )
        derived_key = storage.build_storage_key(
            original.user_id,
            f"{original.media_type}_AIGC",
            f"{content_identifier}.bin",
        )
        derived = MediaObject(
            user_id=original.user_id,
            project_id=original.project_id,
            bucket=storage.bucket,
            storage_key=derived_key,
            original_filename=original.original_filename,
            mime_type=original.mime_type,
            size_bytes=original.size_bytes,
            sha256=original.sha256,
            media_type=original.media_type,
            status=MediaObjectStatus.UPLOADING.value,
            aigc_label_required=True,
            label_status=AIGCLabelStatus.PROCESSING.value,
            label_policy_version=policy_version,
            content_identifier=content_identifier,
            derived_from_media_object_id=original.id,
        )
        self.session.add(derived)
        await self.session.flush()
        try:
            original_bytes = await asyncio.to_thread(
                storage.read_bytes,
                original.storage_key,
                max_size_bytes=max(original.size_bytes, 1),
            )
            labeled_bytes = await asyncio.to_thread(self.labeler, original_bytes, original)
            if not labeled_bytes:
                raise ValueError("标识处理器返回空媒体")
            await asyncio.to_thread(
                storage.upload_bytes,
                derived_key,
                labeled_bytes,
                content_type=original.mime_type,
            )
            derived.status = MediaObjectStatus.READY.value
            derived.size_bytes = len(labeled_bytes)
            await self.mark_applied(
                derived,
                policy_version=policy_version,
                payload={
                    "explicit": True,
                    "implicit": True,
                    "source_media_object_id": str(original.id),
                    "context": label_context or {},
                },
                content_identifier=content_identifier,
            )
            return LabelResult(media=derived, succeeded=True, derived=True)
        except Exception as exc:
            derived.status = MediaObjectStatus.FAILED.value
            await self.mark_failed(
                derived,
                policy_version=policy_version,
                error_code=ErrorCode.AIGC_LABEL_FAILED,
                details={"message": str(exc)[:500]},
            )
            return LabelResult(media=derived, succeeded=False, derived=True)

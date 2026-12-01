"""Novel 上传、校验和解析 Job 创建。"""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.prompts.registry import PromptRegistry
from app.ai.services.model_resolver import resolve_llm_config
from app.core.config import Settings
from app.core.constants import MediaObjectStatus, NovelParseStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError, ConflictError, ResourceNotFound
from app.core.permissions import get_owned_project_or_404
from app.db.models.job import Job
from app.db.models.media import MediaObject
from app.db.models.novel import Novel
from app.db.models.user import User
from app.media.storage import StorageService
from app.modules.jobs.schemas import JobAccepted
from app.modules.jobs.service import JobService
from app.modules.novels.repository import NovelRepository
from app.modules.novels.schemas import (
    CompleteNovelUpload,
    NovelChapterOut,
    NovelOut,
    NovelUploadCreate,
    NovelUploadTicket,
    ParseNovelRequest,
)
from app.modules.preferences.service import UserPreferenceService
from app.realtime.event_bus import RedisEventBus
from app.utils.file_validation import (
    check_checksum,
    normalize_filename,
    validate_declared_file,
    validate_file_bytes,
)


class NovelService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        storage: StorageService,
        event_bus: RedisEventBus | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.storage = storage
        self.event_bus = event_bus
        self.repository = NovelRepository(session)

    async def begin_upload(
        self,
        *,
        user: User,
        project_id: uuid.UUID,
        payload: NovelUploadCreate,
    ) -> NovelUploadTicket:
        await get_owned_project_or_404(self.session, user.id, project_id)
        max_bytes = self.settings.max_upload_size_mb * 1024 * 1024
        safe_name, suffix = validate_declared_file(
            filename=payload.filename,
            content_type=payload.content_type,
            size_bytes=payload.size_bytes,
            max_size_bytes=max_bytes,
        )
        await asyncio.to_thread(self.storage.ensure_bucket)
        storage_key = self.storage.build_storage_key(user.id, "NOVEL", safe_name)
        media = MediaObject(
            user_id=user.id,
            project_id=project_id,
            bucket=self.storage.bucket,
            storage_key=storage_key,
            original_filename=safe_name,
            mime_type=payload.content_type,
            size_bytes=payload.size_bytes,
            sha256=payload.sha256.lower() if payload.sha256 else None,
            media_type="NOVEL",
            status=MediaObjectStatus.UPLOADING.value,
            aigc_label_required=False,
            label_payload={"policy_applicable": False, "reason": "USER_UPLOAD_NOVEL"},
            label_policy_version="user-upload-v1",
        )
        self.session.add(media)
        await self.session.flush()
        novel = Novel(
            project_id=project_id,
            media_object_id=media.id,
            title=Path(safe_name).stem,
            original_filename=safe_name,
            parse_status=NovelParseStatus.UPLOADING.value,
        )
        await self.repository.add(novel)
        presigned = await asyncio.to_thread(
            self.storage.presign_upload,
            storage_key,
            content_type=payload.content_type,
        )
        return NovelUploadTicket(
            novel_id=novel.id,
            media_object_id=media.id,
            upload_url=presigned.url,
            upload_method=presigned.method,
            upload_headers=presigned.headers,
            expires_at=presigned.expires_at,
        )

    async def complete_upload(
        self,
        *,
        user_id: uuid.UUID,
        novel_id: uuid.UUID,
        payload: CompleteNovelUpload,
    ) -> NovelOut:
        novel = await self.repository.get_owned(novel_id, user_id, for_update=True)
        if novel is None:
            raise ResourceNotFound("小说不存在")
        if novel.parse_status != NovelParseStatus.UPLOADING.value:
            return await self.get_out(novel.id, user_id)
        media = await self.session.get(MediaObject, novel.media_object_id)
        if media is None:
            raise ResourceNotFound("小说媒体对象不存在")
        max_bytes = self.settings.max_upload_size_mb * 1024 * 1024
        expected_size = payload.size_bytes or media.size_bytes
        metadata = await asyncio.to_thread(
            self.storage.validate_head,
            media.storage_key,
            expected_size=expected_size,
            max_size_bytes=max_bytes,
        )
        declared_type = (payload.content_type or media.mime_type).split(";", 1)[0].strip().lower()
        actual_type = (metadata.content_type or "").split(";", 1)[0].strip().lower()
        if actual_type and actual_type != declared_type:
            raise AppError(
                422,
                ErrorCode.FILE_VALIDATION_FAILED,
                "对象存储中的 MIME 与声明不一致",
                details={"declared": declared_type, "actual": actual_type},
            )
        data = await asyncio.to_thread(
            self.storage.read_bytes,
            media.storage_key,
            max_size_bytes=max_bytes,
        )
        _, suffix = normalize_filename(novel.original_filename)
        validate_file_bytes(data, suffix)
        checksum = check_checksum(data, payload.checksum or media.sha256)
        media.size_bytes = len(data)
        media.sha256 = checksum
        media.status = MediaObjectStatus.READY.value
        novel.parse_status = NovelParseStatus.UPLOADED.value
        await self.session.flush()
        return await self._to_out(novel)

    async def list(
        self,
        *,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
        offset: int,
        limit: int,
    ) -> tuple[list[NovelOut], int]:
        await get_owned_project_or_404(self.session, user_id, project_id)
        rows, total = await self.repository.list_for_project(
            project_id,
            offset=offset,
            limit=limit,
        )
        return [await self._to_out(row) for row in rows], total

    async def get_out(self, novel_id: uuid.UUID, user_id: uuid.UUID) -> NovelOut:
        novel = await self.repository.get_owned(novel_id, user_id)
        if novel is None:
            raise ResourceNotFound("小说不存在")
        return await self._to_out(novel)

    async def create_parse_job_in_transaction(
        self,
        *,
        user: User,
        novel_id: uuid.UUID,
        payload: ParseNovelRequest,
    ):
        novel = await self.repository.get_owned(novel_id, user.id, for_update=True)
        if novel is None:
            raise ResourceNotFound("小说不存在")
        if novel.parse_status == NovelParseStatus.PARSING.value:
            active = await self.repository.active_parse_job(novel.project_id, novel.id)
            if active is not None:
                raise ConflictError(
                    "小说解析任务正在执行",
                    ErrorCode.JOB_ACTIVE,
                    details={"job_id": str(active.id)},
                    retryable=True,
                )
        if novel.parse_status in {
            NovelParseStatus.UPLOADING.value,
            NovelParseStatus.PARSING.value,
        }:
            raise AppError(
                409,
                ErrorCode.NOVEL_NOT_READY,
                "小说上传尚未完成，禁止解析",
            )
        model = await resolve_llm_config(
            self.session,
            self.settings,
            user_id=user.id,
            model_config_id=payload.model_config_id,
        )
        preferences = await UserPreferenceService(self.session).get_or_create(user.id)
        prompt = PromptRegistry().snapshot("novel.parse", "1.0.0")
        input_payload = {
            "project_id": str(novel.project_id),
            "novel_id": str(novel.id),
            "novel_media_object_id": str(novel.media_object_id),
            "episode_count": payload.episode_count or preferences.default_episode_count,
            "genre": payload.genre,
            "analysis_depth": preferences.analysis_depth,
            "analysis_max_chunks": preferences.analysis_max_chunks,
            "transient_retry_limit": preferences.transient_retry_limit,
            "retry_backoff_seconds": preferences.retry_backoff_seconds,
            "model_config_snapshot": model.snapshot,
            "prompt_snapshot": prompt,
        }
        job, event = await JobService(
            self.session,
            self.settings,
            self.event_bus,
        ).create_job_in_transaction(
            user_id=user.id,
            project_id=novel.project_id,
            job_type="PARSE_NOVEL",
            input_payload=input_payload,
        )
        novel.parse_status = NovelParseStatus.PARSING.value
        await self.session.flush()
        return job, event

    async def _to_out(self, novel: Novel) -> NovelOut:
        chapters = await self.repository.chapters(novel.id)
        return NovelOut(
            id=novel.id,
            project_id=novel.project_id,
            title=novel.title,
            filename=novel.original_filename,
            media_object_id=novel.media_object_id,
            parse_status=novel.parse_status,
            word_count=sum(chapter.word_count for chapter in chapters),
            chapter_count=len(chapters),
            chapters=[
                NovelChapterOut(
                    id=chapter.id,
                    index=chapter.seq,
                    title=chapter.title,
                    word_count=chapter.word_count,
                )
                for chapter in chapters
            ],
            parsed_metadata=novel.parsed_metadata or {},
            created_at=novel.created_at,
            updated_at=novel.updated_at,
        )

    @staticmethod
    def accepted(job: Job) -> JobAccepted:
        return JobAccepted(
            job_id=job.id,
            status=job.status,
            accepted_at=job.created_at,
        )

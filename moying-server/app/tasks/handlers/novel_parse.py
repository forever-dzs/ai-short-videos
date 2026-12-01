"""PARSE_NOVEL Job Handler。"""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import delete

from app.ai.services.novel_analysis import NovelAnalysisPipeline
from app.core.config import Settings
from app.core.constants import NovelParseStatus
from app.db.models.job import Job
from app.db.models.media import MediaObject
from app.db.models.novel import Novel, NovelChapter
from app.media.novel_text import (
    extract_text,
    normalize_novel_text,
    novel_safety_metadata,
    split_chapters,
)
from app.media.storage import StorageService
from app.tasks.handlers.registry import BaseJobHandler, JobCancelled, WorkerJobContext
from app.utils.file_validation import normalize_filename, sha256_bytes, validate_file_bytes


class NovelParseHandler(BaseJobHandler):
    def __init__(self, settings: Settings, storage: StorageService) -> None:
        self.settings = settings
        self.storage = storage

    async def execute(self, job: Job, context: WorkerJobContext) -> dict | None:
        novel_id = uuid.UUID(str(job.input_payload["novel_id"]))
        novel = await context.session.get(Novel, novel_id)
        if novel is None:
            raise RuntimeError("小说不存在")
        media = await context.session.get(MediaObject, novel.media_object_id)
        if media is None:
            raise RuntimeError("小说媒体对象不存在")
        try:
            await context.progress(10, "读取小说文件")
            await context.check_cancel()
            max_bytes = self.settings.max_upload_size_mb * 1024 * 1024
            data = await asyncio.to_thread(
                self.storage.read_bytes,
                media.storage_key,
                max_size_bytes=max_bytes,
            )
            _, suffix = normalize_filename(novel.original_filename)
            validate_file_bytes(data, suffix)
            await context.progress(25, "提取与清洗文本")
            raw_text = extract_text(data, suffix)
            normalized = normalize_novel_text(raw_text)
            parsed_chapters = split_chapters(normalized)
            safety = novel_safety_metadata(normalized)
            await context.check_cancel()
            await context.progress(40, "章节识别完成")
            chapter_rows = [
                NovelChapter(
                    novel_id=novel.id,
                    seq=chapter.seq,
                    title=chapter.title,
                    content=chapter.content,
                    content_hash=chapter.content_hash,
                    word_count=chapter.word_count,
                )
                for chapter in parsed_chapters
            ]
            snapshot = job.input_payload.get("model_config_snapshot", {})
            model_config_id = snapshot.get("model_config_id")
            analysis = await NovelAnalysisPipeline(
                context.session,
                self.settings,
            ).analyze(
                job=job,
                novel_title=novel.title,
                chapters=chapter_rows,
                model_config_id=uuid.UUID(model_config_id) if model_config_id else None,
                model_snapshot=snapshot,
            )
            await context.check_cancel()
            await context.progress(90, "保存解析结果")
            await context.session.execute(
                delete(NovelChapter).where(NovelChapter.novel_id == novel.id)
            )
            context.session.add_all(chapter_rows)
            novel.parsed_text = normalized
            novel.parsed_text_hash = sha256_bytes(data)
            novel.parsed_metadata = {
                "analysis": analysis.analysis.model_dump(mode="json"),
                "safety": safety,
                "prompt_snapshot": analysis.prompt_snapshot,
                "model_config_snapshot": analysis.model_snapshot,
                "chapter_count": len(chapter_rows),
                "word_count": sum(chapter.word_count for chapter in chapter_rows),
            }
            novel.parse_status = NovelParseStatus.PARSED.value
            await context.session.flush()
            return {
                "novel_id": str(novel.id),
                "chapter_count": len(chapter_rows),
                "word_count": novel.parsed_metadata["word_count"],
            }
        except JobCancelled:
            await context.session.rollback()
            await self._set_status(context, novel_id, NovelParseStatus.UPLOADED)
            raise
        except Exception:
            await context.session.rollback()
            await self._set_status(context, novel_id, NovelParseStatus.FAILED)
            raise

    @staticmethod
    async def _set_status(
        context: WorkerJobContext,
        novel_id: uuid.UUID,
        status: NovelParseStatus,
    ) -> None:
        novel = await context.session.get(Novel, novel_id, populate_existing=True)
        if novel is not None:
            novel.parse_status = status.value
            await context.session.flush()

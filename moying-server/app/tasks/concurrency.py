"""Worker 按资源类型隔离并发信号量。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from app.core.config import Settings

LLM_JOB_TYPES = {
    "PARSE_NOVEL",
    "GENERATE_SCRIPT",
    "SCRIPT_SPLIT_EPISODES",
    "STORYBOARD_SPLIT",
}


class JobConcurrencyLimiter:
    """不同供应商资源使用独立并发额度，避免图片/视频任务互相饥饿。"""

    def __init__(self, settings: Settings) -> None:
        self._limits = {
            "llm": asyncio.Semaphore(settings.llm_concurrency),
            "image": asyncio.Semaphore(settings.image_concurrency),
            "video": asyncio.Semaphore(settings.video_concurrency),
            "media": asyncio.Semaphore(settings.media_concurrency),
        }

    @asynccontextmanager
    async def slot(self, job_type: str) -> AsyncIterator[None]:
        group = self._group_for(job_type)
        if group is None:
            yield
            return
        async with self._limits[group]:
            yield

    @staticmethod
    def _group_for(job_type: str) -> str | None:
        if job_type in LLM_JOB_TYPES:
            return "llm"
        if job_type == "IMAGE_GENERATION":
            return "image"
        if job_type == "VIDEO_GENERATION_BATCH":
            return "video"
        if job_type == "COMPOSE_EPISODE_VIDEO":
            return "media"
        return None

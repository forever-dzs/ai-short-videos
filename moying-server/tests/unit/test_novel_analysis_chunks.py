"""Novel analysis chunks must bound oversized single-chapter inputs."""

from __future__ import annotations

from types import SimpleNamespace

from app.ai.services.novel_analysis import NovelAnalysisPipeline
from app.core.config import get_settings


def test_oversized_single_chapter_is_split_under_chunk_limit() -> None:
    settings = get_settings().model_copy(
        update={"ai_analysis_chunk_chars": 1200}
    )
    pipeline = NovelAnalysisPipeline(None, settings)
    chapters = [
        SimpleNamespace(title="超长章节", content="剧情推进。" * 1500),
    ]

    chunks = pipeline._chunks(chapters, max_chunks=3)

    assert len(chunks) == 3
    assert all(len(chunk) <= 1200 for chunk in chunks)
    assert all("超长章节" in chunk for chunk in chunks)


def test_chunks_respect_max_chunks_after_long_chapter_split() -> None:
    settings = get_settings().model_copy(
        update={"ai_analysis_chunk_chars": 1000}
    )
    pipeline = NovelAnalysisPipeline(None, settings)
    chapters = [
        SimpleNamespace(title="第一章", content="甲" * 4500),
        SimpleNamespace(title="第二章", content="乙" * 100),
    ]

    chunks = pipeline._chunks(chapters, max_chunks=2)

    assert len(chunks) == 2
    assert all(len(chunk) <= 1000 for chunk in chunks)

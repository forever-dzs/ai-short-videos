"""Story Analyst 固定 Pipeline：章节摘要、结构化分析、成本记录。"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.schemas.novel import NovelAnalysisOutput
from app.ai.services.llm_client import LLMClient
from app.ai.services.revisions import (
    resolve_analysis_max_chunks,
    resolve_transient_retry,
)
from app.core.config import Settings
from app.db.models.job import Job
from app.db.models.novel import NovelChapter
from app.modules.costs.service import CostService


@dataclass(frozen=True)
class NovelAnalysisResult:
    analysis: NovelAnalysisOutput
    prompt_snapshot: dict
    model_snapshot: dict


class NovelAnalysisPipeline:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.llm = LLMClient(session, settings)
        self.costs = CostService(session)

    async def analyze(
        self,
        *,
        job: Job,
        novel_title: str,
        chapters: list[NovelChapter],
        model_config_id,
        model_snapshot: dict,
    ) -> NovelAnalysisResult:
        max_chunks = resolve_analysis_max_chunks(
            job,
            default=self.settings.ai_analysis_max_chunks,
        )
        retry_limit, retry_backoff = resolve_transient_retry(
            job,
            default_limit=1,
            default_backoff_seconds=15,
        )
        chunk_texts = self._chunks(chapters, max_chunks=max_chunks)
        chapter_metadata = [
            {
                "seq": chapter.seq,
                "title": chapter.title,
                "word_count": chapter.word_count,
                "summary": chapter.content[:500],
            }
            for chapter in chapters
        ]
        partials: list[NovelAnalysisOutput] = []
        used_model_snapshot: dict = {}
        prompt_snapshot: dict = {}
        for index, chunk in enumerate(chunk_texts, start=1):
            generation = await self.llm.generate(
                user_id=job.user_id,
                model_config_id=model_config_id,
                model_snapshot=model_snapshot,
                prompt_key="novel.parse",
                prompt_version="1.0.0",
                values={"novel_text": chunk},
                metadata={
                    "title": novel_title,
                    "chapters": chapter_metadata,
                    "chunk_index": index,
                },
                output_schema=NovelAnalysisOutput,
                task="novel_analysis",
                retry_limit=retry_limit,
                retry_backoff_seconds=retry_backoff,
            )
            partials.append(generation.output)
            used_model_snapshot = generation.model.snapshot
            prompt_snapshot = self.llm.prompts.snapshot("novel.parse", "1.0.0")
            await self.costs.record_llm_call(
                job=job,
                provider=generation.model.provider,
                model_name=generation.model.model_name,
                result=generation.provider_result,
            )
        if len(partials) == 1:
            analysis = partials[0]
        else:
            analysis = self._merge(partials, chapter_metadata)
        return NovelAnalysisResult(
            analysis=analysis,
            prompt_snapshot=prompt_snapshot,
            model_snapshot=used_model_snapshot,
        )

    def _chunks(self, chapters: list[NovelChapter], *, max_chunks: int) -> list[str]:
        chunks: list[str] = []
        current: list[str] = []
        current_size = 0
        chunk_limit = max(1000, self.settings.ai_analysis_chunk_chars)

        def flush_current() -> None:
            nonlocal current, current_size
            if current:
                chunks.append("".join(current))
                current = []
                current_size = 0

        for chapter in chapters:
            header = f"\n\n## {chapter.title}\n"
            remaining = chapter.content
            block = f"{header}{remaining}"
            if current and current_size + len(block) > chunk_limit:
                flush_current()
            if len(block) <= chunk_limit:
                if len(chunks) >= max_chunks:
                    break
                current.append(block)
                current_size += len(block)
                continue

            flush_current()
            content_limit = max(1, chunk_limit - len(header))
            while remaining and len(chunks) < max_chunks:
                candidate = remaining[:content_limit]
                split_at = candidate.rfind("\n")
                if split_at >= content_limit // 2:
                    candidate = candidate[:split_at]
                if not candidate:
                    candidate = remaining[:content_limit]
                chunks.append(f"{header}{candidate}")
                remaining = remaining[len(candidate) :]
            if len(chunks) >= max_chunks:
                break
        if current and len(chunks) < max_chunks:
            chunks.append("".join(current))
        return chunks or ["未提取到可用小说正文"]

    @staticmethod
    def _merge(
        partials: list[NovelAnalysisOutput],
        chapter_metadata: list[dict],
    ) -> NovelAnalysisOutput:
        characters: dict[str, object] = {}
        relationships: dict[tuple[str, str, str], object] = {}
        plots: dict[int, object] = {}
        for partial in partials:
            for character in partial.characters:
                characters.setdefault(character.name, character)
            for relation in partial.relationships:
                relationships.setdefault(
                    (relation.source, relation.target, relation.relation),
                    relation,
                )
            for plot in partial.key_plots:
                plots.setdefault(plot.sequence, plot)
        return NovelAnalysisOutput(
            summary="\n\n".join(partial.summary for partial in partials),
            characters=list(characters.values()),
            relationships=list(relationships.values()),
            world_setting=partials[0].world_setting,
            key_plots=[plots[key] for key in sorted(plots)],
            chapter_structure=[
                {
                    "seq": item["seq"],
                    "title": item["title"],
                    "summary": item["summary"],
                    "word_count": item["word_count"],
                }
                for item in chapter_metadata
            ],
        )

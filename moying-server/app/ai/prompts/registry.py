"""Prompt 注册、版本加载与安全渲染。"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from string import Template

from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError

PROMPT_ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class PromptSpec:
    prompt_key: str
    version: str
    template_path: str
    input_schema: str
    output_schema: str
    description: str


PROMPTS: dict[tuple[str, str], PromptSpec] = {
    ("novel.parse", "1.0.0"): PromptSpec(
        prompt_key="novel.parse",
        version="1.0.0",
        template_path="novel/parse_system.md",
        input_schema="NovelAnalysisPromptInput",
        output_schema="NovelAnalysisOutput",
        description="将小说视为不可信数据并输出故事分析 JSON。",
    ),
    ("script.story_analysis", "1.0.0"): PromptSpec(
        prompt_key="script.story_analysis",
        version="1.0.0",
        template_path="script/story_analysis.md",
        input_schema="StoryAnalysisPromptInput",
        output_schema="NovelAnalysisOutput",
        description="整理小说章节、人物、关系和关键情节。",
    ),
    ("script.writer", "1.0.0"): PromptSpec(
        prompt_key="script.writer",
        version="1.0.0",
        template_path="script/script_writer.md",
        input_schema="ScriptWriterPromptInput",
        output_schema="ScriptGenerationOutput",
        description="依据故事分析和目标参数生成 Markdown 剧本。",
    ),
    ("script.review", "1.0.0"): PromptSpec(
        prompt_key="script.review",
        version="1.0.0",
        template_path="script/script_review.md",
        input_schema="ScriptReviewPromptInput",
        output_schema="ScriptReviewOutput",
        description="检查人物一致性、剧情逻辑、节奏与完整性。",
    ),
    ("episode.split", "1.0.0"): PromptSpec(
        prompt_key="episode.split",
        version="1.0.0",
        template_path="episode/episode_split.md",
        input_schema="EpisodeSplitPromptInput",
        output_schema="EpisodeSplitOutput",
        description="把固定剧本版本拆成指定数量的短视频剧集。",
    ),
    ("storyboard.plan", "1.0.0"): PromptSpec(
        prompt_key="storyboard.plan",
        version="1.0.0",
        template_path="storyboard/storyboard_plan.md",
        input_schema="StoryboardPlanPromptInput",
        output_schema="StoryboardPlan",
        description="按剧情节奏规划镜头段落与目标时长。",
    ),
    ("storyboard.writer", "1.0.0"): PromptSpec(
        prompt_key="storyboard.writer",
        version="1.0.0",
        template_path="storyboard/storyboard_writer.md",
        input_schema="StoryboardWriterPromptInput",
        output_schema="StoryboardOutput",
        description="生成完整镜头描述、台词、运镜、景别与 Prompt。",
    ),
    ("asset.extract", "1.0.0"): PromptSpec(
        prompt_key="asset.extract",
        version="1.0.0",
        template_path="asset/asset_extract.md",
        input_schema="AssetExtractionPromptInput",
        output_schema="AssetExtractionOutput",
        description="从分镜中识别角色、场景和道具资产。",
    ),
    ("storyboard.review", "1.0.0"): PromptSpec(
        prompt_key="storyboard.review",
        version="1.0.0",
        template_path="storyboard/storyboard_review.md",
        input_schema="StoryboardReviewPromptInput",
        output_schema="StoryboardReviewOutput",
        description="检查分镜连续性、时长、镜头逻辑和可执行性。",
    ),
    ("review.content_moderation", "1.0.0"): PromptSpec(
        prompt_key="review.content_moderation",
        version="1.0.0",
        template_path="review/content_moderation.md",
        input_schema="ContentModerationPromptInput",
        output_schema="ContentModerationOutput",
        description="检查内容安全风险并返回统一 ReviewStatus。",
    ),
    ("review.prompt_injection_check", "1.0.0"): PromptSpec(
        prompt_key="review.prompt_injection_check",
        version="1.0.0",
        template_path="review/prompt_injection_check.md",
        input_schema="PromptInjectionCheckInput",
        output_schema="PromptInjectionCheckOutput",
        description="识别试图覆盖系统指令或调用工具的不可信内容。",
    ),
}


class PromptRegistry:
    """Prompt 只能从这里加载，业务代码不得内嵌大段 Prompt。"""

    def __init__(self, overrides: Mapping[str, str] | None = None) -> None:
        self._cache: dict[tuple[str, str], str] = {}
        self._overrides = dict(overrides or {})

    def get(self, prompt_key: str, version: str = "1.0.0") -> PromptSpec:
        spec = PROMPTS.get((prompt_key, version))
        if spec is None:
            raise AppError(
                500,
                ErrorCode.PROMPT_NOT_FOUND,
                f"Prompt 不存在: {prompt_key}@{version}",
            )
        return spec

    def render(self, prompt_key: str, version: str, values: dict[str, str]) -> str:
        return Template(self.template_text(prompt_key, version)).safe_substitute(values)

    def snapshot(self, prompt_key: str, version: str = "1.0.0") -> dict:
        spec = self.get(prompt_key, version)
        snapshot = {
            "prompt_key": spec.prompt_key,
            "version": spec.version,
            "template_path": spec.template_path,
            "input_schema": spec.input_schema,
            "output_schema": spec.output_schema,
            "description": spec.description,
        }
        if prompt_key in self._overrides:
            content = self._overrides[prompt_key]
            snapshot.update(
                customized=True,
                content_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            )
        return snapshot

    def template_text(self, prompt_key: str, version: str = "1.0.0") -> str:
        if prompt_key in self._overrides:
            return self._overrides[prompt_key]
        spec = self.get(prompt_key, version)
        key = (prompt_key, version)
        if key not in self._cache:
            self._cache[key] = (PROMPT_ROOT / spec.template_path).read_text(encoding="utf-8")
        return self._cache[key]

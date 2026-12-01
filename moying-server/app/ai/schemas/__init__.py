"""AI 输入输出 Schema。"""

from app.ai.schemas.novel import NovelAnalysisOutput
from app.ai.schemas.script import (
    EpisodeSplitOutput,
    ScriptDocument,
    ScriptGenerationOutput,
    ScriptReviewOutput,
)
from app.ai.schemas.storyboard import (
    AssetExtractionOutput,
    ContentModerationOutput,
    PromptInjectionCheckOutput,
    StoryboardOutput,
    StoryboardPlan,
    StoryboardReviewOutput,
)

__all__ = [
    "EpisodeSplitOutput",
    "NovelAnalysisOutput",
    "ScriptDocument",
    "ScriptGenerationOutput",
    "ScriptReviewOutput",
    "AssetExtractionOutput",
    "StoryboardOutput",
    "StoryboardPlan",
    "StoryboardReviewOutput",
    "ContentModerationOutput",
    "PromptInjectionCheckOutput",
]

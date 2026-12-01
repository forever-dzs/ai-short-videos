"""生产 Worker Handler 注册表。"""

from __future__ import annotations

from app.core.config import Settings
from app.media.storage import build_storage_service
from app.tasks.handlers.compose_video import ComposeEpisodeVideoHandler
from app.tasks.handlers.episode_split import EpisodeSplitHandler
from app.tasks.handlers.image_generation import ImageGenerationHandler
from app.tasks.handlers.novel_parse import NovelParseHandler
from app.tasks.handlers.registry import HandlerRegistry
from app.tasks.handlers.script_generate import ScriptGenerateHandler
from app.tasks.handlers.storyboard_split import StoryboardSplitHandler
from app.tasks.handlers.video_generation import VideoGenerationHandler


def build_handler_registry(settings: Settings) -> HandlerRegistry:
    registry = HandlerRegistry()
    storage = build_storage_service(settings)
    registry.register("PARSE_NOVEL", NovelParseHandler(settings, storage))
    registry.register("GENERATE_SCRIPT", ScriptGenerateHandler(settings))
    registry.register("SCRIPT_SPLIT_EPISODES", EpisodeSplitHandler(settings))
    registry.register("STORYBOARD_SPLIT", StoryboardSplitHandler(settings))
    registry.register("IMAGE_GENERATION", ImageGenerationHandler(settings))
    registry.register("VIDEO_GENERATION_BATCH", VideoGenerationHandler(settings))
    registry.register("COMPOSE_EPISODE_VIDEO", ComposeEpisodeVideoHandler(settings))
    return registry

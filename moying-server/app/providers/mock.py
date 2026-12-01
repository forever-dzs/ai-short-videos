"""与生产实现隔离的 Mock Provider，仅用于开发和自动化测试。"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import time
from decimal import Decimal

from app.core.constants import ModelType
from app.providers.base import (
    ImageRequest,
    ImageResult,
    LLMRequest,
    LLMResult,
    LLMUsage,
    MediaUsage,
    ProviderAdapter,
    ProviderTestOutcome,
    ProviderTestRequest,
    VideoQueryResult,
    VideoSubmitRequest,
    VideoSubmitResult,
)


class MockProviderAdapter(ProviderAdapter):
    supported_model_types = frozenset({ModelType.LLM, ModelType.IMAGE, ModelType.VIDEO})
    adapter_version = "1.0.0"
    capability_version = "mock-v1"
    _video_status: dict[str, VideoQueryResult] = {}

    async def test_connection(self, request: ProviderTestRequest) -> ProviderTestOutcome:
        started = time.perf_counter()
        await asyncio.sleep(0)
        if request.model_name.strip().lower() in {"invalid", "fail"}:
            return ProviderTestOutcome(
                succeeded=False,
                error_code="MODEL_CONFIG_INVALID",
                message="Mock Provider 连接测试失败",
            )
        return ProviderTestOutcome(
            succeeded=True,
            latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
            message="连接成功",
        )

    async def generate_json(self, request: LLMRequest) -> LLMResult:
        await asyncio.sleep(0)
        content = self._content(request)
        input_tokens = max(1, len(request.user_prompt) // 4)
        output_tokens = max(1, len(json.dumps(content, ensure_ascii=False)) // 4)
        return LLMResult(
            content=content,
            model_name=request.model_name,
            request_id=f"mock-{hashlib.sha256(request.user_prompt.encode()).hexdigest()[:12]}",
            usage=LLMUsage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                amount=Decimal("0.01"),
                currency="USD",
                source="ESTIMATED",
                price_version="mock-1.0.0",
            ),
        )

    async def generate_image(self, request: ImageRequest) -> ImageResult:
        content = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9ZQmcAAAAASUVORK5CYII="
        )
        return ImageResult(
            content=content,
            mime_type="image/png",
            request_id=f"mock-image-{hashlib.sha256(request.prompt.encode()).hexdigest()[:12]}",
            usage=MediaUsage(
                image_count=1,
                amount=Decimal("0.02"),
                currency="USD",
                source="ESTIMATED",
                price_version="mock-image-1.0.0",
            ),
        )

    async def submit_video(self, request: VideoSubmitRequest) -> VideoSubmitResult:
        segment_key = str(request.metadata.get("segment_id", ""))
        task_id = (
            "mock-video-"
            + hashlib.sha256(f"{request.prompt}:{segment_key}".encode()).hexdigest()[:16]
        )
        result = VideoQueryResult(
            status="SUCCEEDED",
            result_url=f"mock://video/{task_id}.mp4",
            result_payload={"task_id": task_id},
            usage=MediaUsage(
                video_seconds=request.duration_sec,
                amount=Decimal("0.10"),
                currency="USD",
                source="ESTIMATED",
                price_version="mock-video-1.0.0",
            ),
        )
        self._video_status[task_id] = result
        return VideoSubmitResult(
            provider_task_id=task_id,
            status="RUNNING",
            response_payload={"task_id": task_id},
        )

    async def query_video(
        self,
        provider_task_id: str,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model_name: str | None = None,
    ) -> VideoQueryResult:
        return self._video_status.get(
            provider_task_id,
            VideoQueryResult(status="UNKNOWN"),
        )

    @staticmethod
    def _content(request: LLMRequest) -> dict:
        metadata = request.metadata
        if request.task == "novel_analysis":
            chapters = metadata.get("chapters", [])
            title = metadata.get("title") or "未命名小说"
            return {
                "summary": f"《{title}》围绕主要人物冲突展开，具备清晰的起承转合。",
                "characters": [
                    {
                        "name": "主角",
                        "role": "主角",
                        "description": "推动核心冲突的人物",
                        "aliases": [],
                    },
                    {
                        "name": "关键配角",
                        "role": "配角",
                        "description": "影响主角选择的人物",
                        "aliases": [],
                    },
                ],
                "relationships": [
                    {
                        "source": "主角",
                        "target": "关键配角",
                        "relation": "命运牵连",
                        "description": "两人共同推动主要剧情。",
                    }
                ],
                "world_setting": {
                    "setting": "故事发生的主要环境",
                    "time_period": "未明确时代",
                    "rules": ["遵循小说内部既定规则"],
                },
                "key_plots": [
                    {"sequence": 1, "summary": "核心矛盾出现", "importance": 5},
                    {"sequence": 2, "summary": "人物关系发生转折", "importance": 4},
                    {"sequence": 3, "summary": "冲突进入高潮", "importance": 5},
                ],
                "chapter_structure": [
                    {
                        "seq": item.get("seq", index + 1),
                        "title": item.get("title", f"第{index + 1}章"),
                        "summary": item.get("summary") or "章节推进主要剧情。",
                        "word_count": item.get("word_count", 0),
                    }
                    for index, item in enumerate(chapters[:60])
                ],
            }
        if request.task == "script_generation":
            parameters = metadata.get("parameters", {})
            episode_count = parameters.get("episode_count", 20)
            analysis_summary = metadata.get("analysis", {}).get("summary", "故事梗概")
            feedback = metadata.get("review_feedback")
            revision = f"\n\n> 修订说明：{feedback}" if feedback else ""
            episode_sections = "\n\n".join(
                (
                    f"## 第{index}集 剧情推进\n\n"
                    f"第 {index} 集围绕阶段性冲突展开，主角做出新的选择。"
                )
                for index in range(1, int(episode_count) + 1)
            )
            markdown = (
                f"# {metadata.get('project_name', '剧本')}\n\n"
                f"## 故事梗概\n\n{analysis_summary}\n\n"
                f"## 创作参数\n\n- 集数：{episode_count}\n"
                f"- 单集时长：{parameters.get('target_duration_sec', 90)} 秒\n"
                f"- 画面比例：{parameters.get('aspect_ratio', '9:16')}\n\n"
                f"{episode_sections}{revision}"
            )
            return {
                "title": metadata.get("project_name", "剧本"),
                "logline": analysis_summary,
                "markdown": markdown,
            }
        if request.task == "script_review":
            return {
                "status": "APPROVED",
                "score": 88,
                "issues": [],
                "feedback": "人物动机清晰，主线完整，可直接进入分集。",
            }
        if request.task == "episode_split":
            count = int(metadata.get("episode_count", 20))
            duration = int(metadata.get("target_duration_sec", 90))
            title = metadata.get("script_title", "分集内容")
            return {
                "episodes": [
                    {
                        "episode_no": index + 1,
                        "title": f"{title} · 第{index + 1}集",
                        "content_markdown": (
                            f"## 第{index + 1}集\n\n" "本集围绕阶段性冲突推进，并在结尾留下悬念。"
                        ),
                        "target_duration_sec": duration,
                    }
                    for index in range(count)
                ]
            }
        if request.task == "storyboard_plan":
            target = float(metadata.get("target_duration_sec", 90))
            shot_duration = float(metadata.get("default_shot_duration_sec", 15))
            strategy = metadata.get("duration_strategy", "AI_ADAPTIVE")
            count = max(1, int((target + shot_duration - 1) // shot_duration))
            beat_duration = target / count if strategy == "AI_ADAPTIVE" else shot_duration
            return {
                "beats": [
                    {
                        "beat_no": index + 1,
                        "summary": f"第 {index + 1} 个镜头段落推进剧情。",
                        "target_duration_sec": round(beat_duration, 2),
                    }
                    for index in range(count)
                ]
            }
        if request.task == "storyboard_writer":
            beats = metadata.get("beats", [])
            return {
                "shots": [
                    {
                        "shot_no": index + 1,
                        "title": f"镜头 {index + 1}",
                        "scene_description": beat.get("summary", "场景继续推进。"),
                        "dialogue": "角色：我们必须在这里做出选择。",
                        "camera_movement": "缓慢推进",
                        "image_prompt": "电影感画面，明确主体与环境，竖屏构图",
                        "video_prompt": "人物动作连贯，镜头缓慢推进，情绪紧张",
                        "duration_sec": beat.get("target_duration_sec", 15),
                        "shot_size": "MEDIUM",
                        "review_status": "PENDING",
                    }
                    for index, beat in enumerate(beats)
                ]
            }
        if request.task == "asset_extract":
            shots = metadata.get("shots", [])
            shot_nos = [int(shot.get("shot_no", index + 1)) for index, shot in enumerate(shots)]
            return {
                "assets": [
                    {
                        "asset_type": "CHARACTER",
                        "name": "主角",
                        "description": "推动剧情的主要人物。",
                        "prompt": "古风人物，正面全身，统一服装与比例",
                        "relation_type": "CHARACTER",
                        "shot_nos": shot_nos,
                    },
                    {
                        "asset_type": "SCENE",
                        "name": "主要场景",
                        "description": "镜头发生的核心环境。",
                        "prompt": "古风电影场景，空间层次清晰",
                        "relation_type": "SCENE",
                        "shot_nos": shot_nos,
                    },
                ]
            }
        if request.task == "storyboard_review":
            return {
                "status": "APPROVED",
                "score": 86,
                "issues": [],
                "feedback": "镜头顺序、时长和内容清晰，可进入资产生成。",
            }
        if request.task == "content_moderation":
            return {
                "status": "APPROVED",
                "reason": "未发现高风险内容。",
                "risk_categories": [],
            }
        if request.task == "prompt_injection_check":
            return {
                "detected": False,
                "indicators": [],
                "risk_level": "LOW",
            }
        return {"result": "ok"}

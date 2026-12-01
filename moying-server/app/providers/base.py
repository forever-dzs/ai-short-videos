"""所有供应商调用的统一接口。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.core.constants import ModelType
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError


@dataclass(frozen=True)
class ProviderTestRequest:
    provider: str
    model_type: ModelType
    model_name: str
    api_key: str
    base_url: str | None
    protocol_config: dict[str, Any] | None = None


@dataclass(frozen=True)
class ProviderTestOutcome:
    succeeded: bool
    latency_ms: int | None = None
    error_code: str | None = None
    message: str | None = None


@dataclass(frozen=True)
class LLMRequest:
    provider: str
    model_name: str
    api_key: str
    base_url: str | None
    system_prompt: str
    user_prompt: str
    task: str
    metadata: dict[str, Any]
    protocol_config: dict[str, Any] | None = None


@dataclass(frozen=True)
class LLMUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    amount: Decimal | None = None
    currency: str | None = None
    source: str | None = None
    price_version: str | None = None


@dataclass(frozen=True)
class LLMResult:
    content: dict[str, Any]
    model_name: str
    usage: LLMUsage
    request_id: str | None = None
    finish_reason: str | None = None


@dataclass(frozen=True)
class ImageRequest:
    provider: str
    model_name: str
    api_key: str
    base_url: str | None
    prompt: str
    metadata: dict[str, Any]
    protocol_config: dict[str, Any] | None = None


@dataclass(frozen=True)
class MediaUsage:
    image_count: int | None = None
    video_seconds: Decimal | None = None
    amount: Decimal | None = None
    currency: str | None = None
    source: str | None = None
    price_version: str | None = None


@dataclass(frozen=True)
class ImageResult:
    content: bytes
    mime_type: str
    usage: MediaUsage
    request_id: str | None = None


@dataclass(frozen=True)
class VideoSubmitRequest:
    provider: str
    model_name: str
    api_key: str
    base_url: str | None
    prompt: str
    duration_sec: Decimal
    aspect_ratio: str
    reference_media: list[dict[str, Any]]
    metadata: dict[str, Any]
    protocol_config: dict[str, Any] | None = None
    first_frame: dict[str, Any] | None = None
    last_frame: dict[str, Any] | None = None
    reference_images: list[dict[str, Any]] = field(default_factory=list)
    reference_videos: list[dict[str, Any]] = field(default_factory=list)
    reference_audios: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class VideoSubmitResult:
    provider_task_id: str
    status: str
    response_payload: dict[str, Any]
    usage: MediaUsage | None = None


@dataclass(frozen=True)
class VideoQueryResult:
    status: str
    result_url: str | None = None
    result_payload: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    usage: MediaUsage | None = None
    download_headers: dict[str, str] | None = None


class ProviderAdapter(ABC):
    """业务模块只能依赖该接口，不直接调用供应商 SDK。"""

    supported_model_types: frozenset[ModelType] = frozenset()
    adapter_version: str = "1.0.0"
    capability_version: str = "1.0.0"
    supports_connection_test: bool = True
    requires_base_url: bool = False
    max_reference_media: int | None = None

    @abstractmethod
    async def test_connection(self, request: ProviderTestRequest) -> ProviderTestOutcome:
        """执行轻量连通性测试，不得持久化或记录 API Key。"""

    def supports_model_type(self, model_type: ModelType) -> bool:
        return model_type in self.supported_model_types

    def video_supported_durations(
        self,
        model_name: str,
    ) -> tuple[Decimal, ...] | None:
        del model_name
        return None

    def validate_video_duration(
        self,
        model_name: str,
        duration_sec: Decimal,
    ) -> None:
        supported = self.video_supported_durations(model_name)
        if supported is None or duration_sec in supported:
            return
        maximum = max(supported)
        raise AppError(
            422,
            ErrorCode.VIDEO_DURATION_UNSUPPORTED,
            f"{model_name} 最多支持单镜头时长 {float(maximum):g} 秒，"
            f"当前镜头时长为 {float(duration_sec):g} 秒",
            details={
                "model_name": model_name,
                "duration_sec": float(duration_sec),
                "max_duration_sec": float(maximum),
                "supported_durations": [float(item) for item in supported],
            },
        )

    async def generate_json(self, request: LLMRequest) -> LLMResult:
        """生成结构化 JSON；业务层仍需执行 Pydantic 校验。"""
        raise AppError(
            422,
            ErrorCode.UNSUPPORTED_PROVIDER,
            f"Provider {request.provider} 不支持语言模型生成",
        )

    async def generate_image(self, request: ImageRequest) -> ImageResult:
        raise AppError(
            422,
            ErrorCode.UNSUPPORTED_PROVIDER,
            f"Provider {request.provider} 不支持图片生成",
        )

    async def submit_video(self, request: VideoSubmitRequest) -> VideoSubmitResult:
        raise AppError(
            422,
            ErrorCode.UNSUPPORTED_PROVIDER,
            f"Provider {request.provider} 不支持视频生成",
        )

    async def query_video(
        self,
        provider_task_id: str,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model_name: str | None = None,
        protocol_config: dict[str, Any] | None = None,
    ) -> VideoQueryResult:
        raise AppError(
            422,
            ErrorCode.UNSUPPORTED_PROVIDER,
            "Provider 不支持视频任务查询",
        )

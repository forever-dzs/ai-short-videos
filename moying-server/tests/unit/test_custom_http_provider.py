"""Declarative custom HTTP provider behavior without external network calls."""

from __future__ import annotations

import base64
import json
from decimal import Decimal

import pytest

from app.core.config import get_settings
from app.core.constants import ModelType
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.core.safe_http import ProviderProtocolError, SafeHttpResponse
from app.providers.base import (
    ImageRequest,
    LLMRequest,
    ProviderTestRequest,
    VideoSubmitRequest,
)
from app.providers.custom_http import CustomHttpProviderAdapter
from app.providers.generic_config import (
    ProtocolConfigError,
    add_query_auth,
    apply_media_mappings,
    build_auth_headers,
    extract_json_path,
    parse_protocol_config,
    render_template,
)


class FakeSafeClient:
    responses: list[SafeHttpResponse] = []
    requests: list[dict] = []

    def __init__(self, _settings) -> None:
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def request(self, method, url, **kwargs):
        self.requests.append({"method": method, "url": url, **kwargs})
        return self.responses.pop(0)

    async def get(self, url, **kwargs):
        self.requests.append({"method": "GET", "url": url, **kwargs})
        return self.responses.pop(0)


def _response(
    payload,
    *,
    status_code: int = 200,
    content_type: str = "application/json",
) -> SafeHttpResponse:
    content = (
        payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
    )
    return SafeHttpResponse(
        status_code=status_code,
        headers={"Content-Type": content_type},
        content=content,
        latency_ms=12,
    )


def _llm_protocol() -> dict:
    return {
        "schema_version": "1.0",
        "endpoint_url": "https://api.example.com/v1/chat/completions",
        "method": "POST",
        "auth": {"type": "HEADER", "header_name": "X-API-Key", "prefix": ""},
        "headers": {"X-Trace": "{{task}}", "X-Key": "{{api_key}}"},
        "request_template": {
            "model": "{{model_name}}",
            "messages": "{{messages}}",
            "response_format": {"type": "json_object"},
            "max_completion_tokens": 8192,
        },
        "response_mapping": {
            "content_path": "choices.0.message.content",
            "finish_reason_path": "choices.0.finish_reason",
            "input_tokens_path": "usage.prompt_tokens",
            "output_tokens_path": "usage.completion_tokens",
            "request_id_path": "id",
        },
    }


def _image_protocol(base64_path: bool = True) -> dict:
    return {
        "schema_version": "1.0",
        "endpoint_url": "https://api.example.com/v1/images/generations",
        "request_template": {
            "model": "{{model_name}}",
            "prompt": "{{prompt}}",
        },
        "response_mapping": (
            {"image_base64_path": "data.0.b64_json"}
            if base64_path
            else {"image_url_path": "data.0.url"}
        ),
    }


def _video_protocol() -> dict:
    return {
        "schema_version": "1.0",
        "endpoint_url": "https://api.example.com/v1/videos",
        "request_template": {
            "model": "{{model_name}}",
            "prompt": "{{prompt}}",
            "duration": "{{duration_sec}}",
            "aspect_ratio": "{{aspect_ratio}}",
        },
        "response_mapping": {"error_message_path": "error.message"},
        "video": {
            "query_url": "https://api.example.com/v1/videos/{{task_id}}",
            "task_id_path": "data.task_id",
            "status_path": "data.status",
            "result_url_path": "data.output.url",
            "query_method": "GET",
            "status_mapping": {
                "queued": "QUEUED",
                "running": "RUNNING",
                "done": "SUCCEEDED",
                "failed": "FAILED",
            },
            "supported_durations": [5, 10],
        },
    }


def test_template_rendering_and_json_path_extraction() -> None:
    context = {
        "model_name": "model-a",
        "messages": [{"role": "user", "content": "hello"}],
        "metadata": {"seed": 7},
    }
    rendered = render_template(
        {
            "model": "{{model_name}}",
            "messages": "{{messages}}",
            "seed": "{{metadata.seed}}",
            "label": "model={{model_name}}",
        },
        context,
    )
    assert rendered == {
        "model": "model-a",
        "messages": [{"role": "user", "content": "hello"}],
        "seed": 7,
        "label": "model=model-a",
    }
    assert extract_json_path({"items": [{"id": "task-1"}]}, "items.0.id") == "task-1"
    with pytest.raises(ProtocolConfigError):
        render_template("{{unknown}}", context)


def test_auth_header_and_query_injection() -> None:
    protocol = parse_protocol_config(_llm_protocol(), ModelType.LLM)
    headers = build_auth_headers(
        protocol.auth,
        "secret-key",
        {"task": "job-1", "api_key": "secret-key"},
        protocol.headers,
    )
    assert headers["X-API-Key"] == "secret-key"
    assert headers["X-Trace"] == "job-1"
    assert headers["X-Key"] == "secret-key"
    assert (
        add_query_auth(
            "https://api.example.com/v1/items?existing=1",
            parse_protocol_config(
                {
                    **_llm_protocol(),
                    "auth": {"type": "QUERY", "query_param": "token"},
                },
                ModelType.LLM,
            ).auth,
            "a b",
        )
        == "https://api.example.com/v1/items?existing=1&token=a+b"
    )


def test_model_type_specific_mapping_validation() -> None:
    incomplete = _llm_protocol()
    incomplete["response_mapping"] = {}
    with pytest.raises(ProtocolConfigError):
        parse_protocol_config(incomplete, ModelType.LLM)

    video = _video_protocol()
    video.pop("video")
    with pytest.raises(ProtocolConfigError):
        parse_protocol_config(video, ModelType.VIDEO)


def test_media_mappings_support_set_append_and_merge() -> None:
    protocol = parse_protocol_config(
        {
            **_llm_protocol(),
            "media_mappings": [
                {
                    "source": "first_frame",
                    "target_path": "image",
                    "operation": "set",
                    "value_template": "{{url}}",
                },
                {
                    "source": "reference_images",
                    "target_path": "metadata.images",
                    "operation": "append_each",
                    "item_template": {"url": "{{url}}", "index": "{{index}}"},
                },
                {
                    "source": "last_frame",
                    "target_path": "metadata",
                    "operation": "merge",
                    "item_template": {"last_frame": "{{url}}"},
                },
            ],
        },
        ModelType.LLM,
    )
    payload = apply_media_mappings(
        {"model": "test"},
        protocol.media_mappings,
        {
            "first_frame": {"url": "https://cdn/first.png"},
            "last_frame": {"url": "https://cdn/last.png"},
            "reference_images": [
                {"url": "https://cdn/ref-1.png"},
                {"url": "https://cdn/ref-2.png"},
            ],
        },
    )
    assert payload == {
        "model": "test",
        "image": "https://cdn/first.png",
        "metadata": {
            "images": [
                {"url": "https://cdn/ref-1.png", "index": 0},
                {"url": "https://cdn/ref-2.png", "index": 1},
            ],
            "last_frame": "https://cdn/last.png",
        },
    }


@pytest.mark.asyncio
async def test_default_connection_test_uses_configured_method(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    FakeSafeClient.requests = []
    FakeSafeClient.responses = [
        _response(
            {
                "choices": [
                    {
                        "message": {"content": json.dumps({"ok": True})},
                        "finish_reason": "stop",
                    }
                ]
            }
        )
    ]
    outcome = await CustomHttpProviderAdapter(get_settings()).test_connection(
        ProviderTestRequest(
            provider="custom-http",
            model_type=ModelType.LLM,
            model_name="custom-llm",
            api_key="secret",
            base_url=None,
            protocol_config=_llm_protocol(),
        )
    )
    assert outcome.succeeded is True
    assert outcome.message == "HTTP 与结构化 JSON 输出测试通过"
    request = FakeSafeClient.requests[0]
    assert request["method"] == "POST"
    request_payload = json.loads(request["content"])
    assert request_payload["response_format"] == {"type": "json_object"}
    assert request_payload["messages"][1]["content"].startswith("Return exactly")


@pytest.mark.asyncio
async def test_default_connection_test_honors_get_protocol(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    FakeSafeClient.requests = []
    FakeSafeClient.responses = [_response({"status": "ok"})]
    protocol = _llm_protocol()
    protocol["method"] = "GET"
    outcome = await CustomHttpProviderAdapter(get_settings()).test_connection(
        ProviderTestRequest(
            provider="custom-http",
            model_type=ModelType.LLM,
            model_name="custom-llm",
            api_key="secret",
            base_url=None,
            protocol_config=protocol,
        )
    )
    assert outcome.succeeded is True
    request = FakeSafeClient.requests[0]
    assert request["method"] == "GET"
    assert request["content"] is None


@pytest.mark.asyncio
async def test_partial_test_config_inherits_protocol_method(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    FakeSafeClient.requests = []
    FakeSafeClient.responses = [_response({"status": "ok"})]
    protocol = _llm_protocol()
    protocol["test"] = {"url": "https://api.example.com/v1/health"}
    outcome = await CustomHttpProviderAdapter(get_settings()).test_connection(
        ProviderTestRequest(
            provider="custom-http",
            model_type=ModelType.LLM,
            model_name="custom-llm",
            api_key="secret",
            base_url=None,
            protocol_config=protocol,
        )
    )
    assert outcome.succeeded is True
    request = FakeSafeClient.requests[0]
    assert request["method"] == "POST"
    assert request["content"] == b"{}"
    assert request["url"] == "https://api.example.com/v1/health"


@pytest.mark.asyncio
async def test_default_connection_test_rejects_missing_endpoint(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    FakeSafeClient.responses = [_response(b"not found", status_code=404)]
    outcome = await CustomHttpProviderAdapter(get_settings()).test_connection(
        ProviderTestRequest(
            provider="custom-http",
            model_type=ModelType.LLM,
            model_name="custom-llm",
            api_key="secret",
            base_url=None,
            protocol_config=_llm_protocol(),
        )
    )
    assert outcome.succeeded is False
    assert outcome.error_code == ErrorCode.PROVIDER_BASE_URL_INVALID


@pytest.mark.asyncio
async def test_generation_uses_configured_content_type(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    FakeSafeClient.requests = []
    FakeSafeClient.responses = [
        _response({"choices": [{"message": {"content": json.dumps({"ok": True})}}]})
    ]
    protocol = _llm_protocol()
    protocol["headers"] = {"Content-Type": "application/vnd.example+json"}
    await CustomHttpProviderAdapter(get_settings()).generate_json(
        LLMRequest(
            provider="custom-http",
            model_name="custom-llm",
            api_key="secret-key",
            base_url=None,
            system_prompt="Return JSON.",
            user_prompt="Return JSON.",
            task="test",
            metadata={},
            protocol_config=protocol,
        )
    )
    assert FakeSafeClient.requests[0]["headers"]["Content-Type"] == "application/vnd.example+json"


@pytest.mark.asyncio
async def test_generic_llm_generation_maps_content_and_usage(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    FakeSafeClient.responses = [
        _response(
            {
                "id": "req-1",
                "choices": [
                    {
                        "message": {"content": json.dumps({"title": "Episode 1"})},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": "11", "completion_tokens": 22},
            }
        )
    ]
    FakeSafeClient.requests = []
    adapter = CustomHttpProviderAdapter(get_settings())

    result = await adapter.generate_json(
        LLMRequest(
            provider="custom-http",
            model_name="custom-llm",
            api_key="secret-key",
            base_url=None,
            system_prompt="Return JSON.",
            user_prompt="Create an episode.",
            task="script_generation",
            metadata={},
            protocol_config=_llm_protocol(),
        )
    )

    assert result.content == {"title": "Episode 1"}
    assert result.request_id == "req-1"
    assert result.usage.input_tokens == 11
    assert result.usage.output_tokens == 22
    assert result.finish_reason == "stop"
    request = FakeSafeClient.requests[0]
    assert request["method"] == "POST"
    assert request["headers"]["X-API-Key"] == "secret-key"
    assert json.loads(request["content"])["messages"][1]["role"] == "user"


@pytest.mark.asyncio
async def test_llm_generation_extracts_json_from_surrounding_text(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    FakeSafeClient.responses = [
        _response(
            {
                "choices": [
                    {
                        "message": {"content": '审核结果如下：\n{"ok":true}\n以上是结果。'},
                        "finish_reason": "stop",
                    }
                ]
            }
        )
    ]
    result = await CustomHttpProviderAdapter(get_settings()).generate_json(
        LLMRequest(
            provider="custom-http",
            model_name="custom-llm",
            api_key="secret-key",
            base_url=None,
            system_prompt="Return JSON.",
            user_prompt="Return JSON.",
            task="test",
            metadata={},
            protocol_config=_llm_protocol(),
        )
    )
    assert result.content == {"ok": True}


@pytest.mark.asyncio
async def test_provider_protocol_error_is_retryable(monkeypatch) -> None:
    class ProtocolErrorClient(FakeSafeClient):
        async def request(self, method, url, **kwargs):
            self.requests.append({"method": method, "url": url, **kwargs})
            raise ProviderProtocolError("incomplete response")

    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", ProtocolErrorClient)

    with pytest.raises(AppError) as error:
        await CustomHttpProviderAdapter(get_settings()).generate_json(
            LLMRequest(
                provider="custom-http",
                model_name="custom-llm",
                api_key="secret-key",
                base_url=None,
                system_prompt="Return JSON.",
                user_prompt="Return JSON.",
                task="test",
                metadata={},
                protocol_config=_llm_protocol(),
            )
        )

    assert error.value.error_code == ErrorCode.PROVIDER_TASK_FAILED
    assert error.value.retryable is True


@pytest.mark.asyncio
async def test_llm_generation_reports_length_truncation(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    FakeSafeClient.responses = [
        _response(
            {
                "choices": [
                    {
                        "message": {"content": '{"episodes":['},
                        "finish_reason": "length",
                    }
                ]
            }
        )
    ]
    with pytest.raises(AppError, match="长度上限被截断") as error:
        await CustomHttpProviderAdapter(get_settings()).generate_json(
            LLMRequest(
                provider="custom-http",
                model_name="custom-llm",
                api_key="secret-key",
                base_url=None,
                system_prompt="Return JSON.",
                user_prompt="Return JSON.",
                task="test",
                metadata={},
                protocol_config=_llm_protocol(),
            )
        )
    assert error.value.retryable is True
    assert error.value.details["finish_reason"] == "length"


@pytest.mark.asyncio
async def test_llm_generation_reports_content_filter(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    FakeSafeClient.responses = [
        _response(
            {
                "choices": [
                    {
                        "message": {
                            "content": (
                                "The request was rejected because it was considered high risk"
                            )
                        },
                        "finish_reason": "content_filter",
                    }
                ]
            }
        )
    ]
    with pytest.raises(AppError) as error:
        await CustomHttpProviderAdapter(get_settings()).generate_json(
            LLMRequest(
                provider="custom-http",
                model_name="custom-llm",
                api_key="secret-key",
                base_url=None,
                system_prompt="Return JSON.",
                user_prompt="Return JSON.",
                task="test",
                metadata={},
                protocol_config=_llm_protocol(),
            )
        )
    assert error.value.error_code == ErrorCode.PROVIDER_CONTENT_FILTERED
    assert error.value.retryable is False
    assert error.value.details["finish_reason"] == "content_filter"
    assert "high risk" in error.value.details["provider_message"]


@pytest.mark.asyncio
async def test_llm_connection_test_rejects_non_json_content(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    FakeSafeClient.responses = [
        _response(
            {
                "choices": [
                    {
                        "message": {"content": "not json"},
                        "finish_reason": "stop",
                    }
                ]
            }
        )
    ]
    outcome = await CustomHttpProviderAdapter(get_settings()).test_connection(
        ProviderTestRequest(
            provider="custom-http",
            model_type=ModelType.LLM,
            model_name="custom-llm",
            api_key="secret",
            base_url=None,
            protocol_config=_llm_protocol(),
        )
    )
    assert outcome.succeeded is False
    assert outcome.error_code == ErrorCode.AI_OUTPUT_INVALID


@pytest.mark.asyncio
async def test_generic_image_supports_base64_and_url_download(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    image_bytes = b"\x89PNG\r\n\x1a\ncustom"
    encoded = base64.b64encode(image_bytes).decode()
    adapter = CustomHttpProviderAdapter(get_settings())

    FakeSafeClient.responses = [_response({"data": [{"b64_json": encoded}]})]
    base64_result = await adapter.generate_image(
        ImageRequest(
            provider="custom-http",
            model_name="custom-image",
            api_key="key",
            base_url=None,
            prompt="A hero",
            metadata={},
            protocol_config=_image_protocol(),
        )
    )
    assert base64_result.content == image_bytes

    FakeSafeClient.responses = [
        _response({"data": [{"url": "https://cdn.example.com/image.png"}]}),
        _response(image_bytes, content_type="image/png"),
    ]
    FakeSafeClient.requests = []
    url_result = await adapter.generate_image(
        ImageRequest(
            provider="custom-http",
            model_name="custom-image",
            api_key="key",
            base_url=None,
            prompt="A hero",
            metadata={},
            protocol_config=_image_protocol(base64_path=False),
        )
    )
    assert url_result.content == image_bytes
    assert url_result.mime_type == "image/png"
    assert FakeSafeClient.requests[1]["url"] == "https://cdn.example.com/image.png"


@pytest.mark.asyncio
async def test_generic_video_submit_query_and_duration_limit(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    adapter = CustomHttpProviderAdapter(get_settings())
    protocol = _video_protocol()
    FakeSafeClient.requests = []
    FakeSafeClient.responses = [
        _response({"data": {"task_id": "video-task-1", "status": "queued"}})
    ]
    submitted = await adapter.submit_video(
        VideoSubmitRequest(
            provider="custom-http",
            model_name="custom-video",
            api_key="key",
            base_url=None,
            prompt="Slow push in",
            duration_sec=Decimal("5"),
            aspect_ratio="9:16",
            reference_media=[],
            metadata={},
            protocol_config=protocol,
        )
    )
    assert submitted.provider_task_id == "video-task-1"
    submitted_payload = json.loads(FakeSafeClient.requests[0]["content"])
    assert submitted_payload["duration"] == 5
    assert isinstance(submitted_payload["duration"], int)

    FakeSafeClient.responses = [
        _response(
            {
                "data": {
                    "task_id": "video-task-1",
                    "status": "done",
                    "output": {"url": "https://cdn.example.com/video.mp4"},
                }
            }
        )
    ]
    queried = await adapter.query_video(
        "video-task-1",
        api_key="key",
        model_name="custom-video",
        protocol_config=protocol,
    )
    assert queried.status == "SUCCEEDED"
    assert queried.result_url == "https://cdn.example.com/video.mp4"

    with pytest.raises(AppError) as error:
        await adapter.submit_video(
            VideoSubmitRequest(
                provider="custom-http",
                model_name="custom-video",
                api_key="key",
                base_url=None,
                prompt="Too long",
                duration_sec=Decimal("14"),
                aspect_ratio="9:16",
                reference_media=[],
                metadata={},
                protocol_config=protocol,
            )
        )
    assert error.value.error_code == ErrorCode.VIDEO_DURATION_UNSUPPORTED
    assert error.value.details["max_duration_sec"] == 10.0


@pytest.mark.asyncio
async def test_video_media_mappings_build_optional_content_items(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    protocol = _video_protocol()
    protocol["request_template"] = {
        "model": "{{model_name}}",
        "content": [{"type": "text", "text": "{{prompt}}"}],
        "duration": "{{duration_sec}}",
    }
    protocol["media_mappings"] = [
        {
            "source": "first_frame",
            "target_path": "content",
            "operation": "append",
            "item_template": {
                "type": "image_url",
                "image_url": {"url": "{{url}}"},
                "role": "first_frame",
            },
            "max_items": 1,
        },
        {
            "source": "reference_images",
            "target_path": "content",
            "operation": "append_each",
            "item_template": {
                "type": "image_url",
                "image_url": {"url": "{{url}}"},
                "role": "reference_image",
            },
            "max_items": 2,
        },
    ]
    FakeSafeClient.requests = []
    FakeSafeClient.responses = [
        _response({"data": {"task_id": "video-task-2", "status": "queued"}})
    ]
    await CustomHttpProviderAdapter(get_settings()).submit_video(
        VideoSubmitRequest(
            provider="custom-http",
            model_name="custom-video",
            api_key="key",
            base_url=None,
            prompt="Use the references",
            duration_sec=Decimal("5"),
            aspect_ratio="9:16",
            reference_media=[],
            metadata={},
            protocol_config=protocol,
            first_frame={"url": "https://cdn.example.com/first.png"},
            last_frame={"url": "https://cdn.example.com/last.png"},
            reference_images=[
                {"url": "https://cdn.example.com/ref-1.png"},
                {"url": "https://cdn.example.com/ref-2.png"},
                {"url": "https://cdn.example.com/ref-3.png"},
            ],
        )
    )
    payload = json.loads(FakeSafeClient.requests[0]["content"])
    assert payload["content"] == [
        {"type": "text", "text": "Use the references"},
        {
            "type": "image_url",
            "image_url": {"url": "https://cdn.example.com/first.png"},
            "role": "first_frame",
        },
        {
            "type": "image_url",
            "image_url": {"url": "https://cdn.example.com/ref-1.png"},
            "role": "reference_image",
        },
        {
            "type": "image_url",
            "image_url": {"url": "https://cdn.example.com/ref-2.png"},
            "role": "reference_image",
        },
    ]


@pytest.mark.asyncio
async def test_video_query_uses_configured_headers_and_error_path(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    protocol = _video_protocol()
    protocol["headers"] = {"X-Common": "common"}
    protocol["video"]["query_headers"] = {"X-Query": "query"}
    protocol["video"]["download_headers"] = {"X-Download": "download"}
    protocol["video"]["error_message_path"] = "data.failure_reason"
    protocol["video"]["status_mapping"]["finished"] = "FAILED"
    FakeSafeClient.requests = []
    FakeSafeClient.responses = [
        _response(
            {
                "data": {
                    "task_id": "video-task-1",
                    "status": "finished",
                    "failure_reason": "provider rejected the prompt",
                }
            }
        )
    ]
    queried = await CustomHttpProviderAdapter(get_settings()).query_video(
        "video-task-1",
        api_key="key",
        model_name="custom-video",
        protocol_config=protocol,
    )
    assert queried.status == "FAILED"
    assert queried.error_message == "provider rejected the prompt"
    request = FakeSafeClient.requests[0]
    assert request["headers"]["X-Common"] == "common"
    assert request["headers"]["X-Query"] == "query"
    assert queried.download_headers is not None
    assert queried.download_headers["X-Common"] == "common"
    assert queried.download_headers["X-Query"] == "query"
    assert queried.download_headers["X-Download"] == "download"


@pytest.mark.asyncio
async def test_video_missing_task_id_is_hard_failure(monkeypatch) -> None:
    monkeypatch.setattr("app.providers.custom_http.SafeHttpClient", FakeSafeClient)
    FakeSafeClient.responses = [_response({"data": {"status": "queued"}})]
    adapter = CustomHttpProviderAdapter(get_settings())

    with pytest.raises(AppError) as error:
        await adapter.submit_video(
            VideoSubmitRequest(
                provider="custom-http",
                model_name="custom-video",
                api_key="key",
                base_url=None,
                prompt="Missing task id",
                duration_sec=Decimal("5"),
                aspect_ratio="9:16",
                reference_media=[],
                metadata={},
                protocol_config=_video_protocol(),
            )
        )
    assert error.value.error_code == ErrorCode.AI_OUTPUT_INVALID

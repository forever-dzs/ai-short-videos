"""Declarative custom HTTP adapter for language, image, and video models."""

from __future__ import annotations

import base64
import json
from decimal import Decimal
from typing import Any
from urllib.parse import urljoin

from app.core.config import Settings
from app.core.constants import ModelType
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.core.safe_http import (
    ProviderProtocolError,
    ProviderResponseTooLarge,
    SafeHttpClient,
    SafeHttpResponse,
    UnsafeUrlError,
)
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
from app.providers.generic_config import (
    GenericProtocolConfig,
    ProtocolConfigError,
    add_query_auth,
    apply_media_mappings,
    build_auth_headers,
    extract_json_path,
    parse_protocol_config,
    provider_error_message,
    render_template,
)
from app.providers.response_parsing import (
    content_type as _content_type,
)
from app.providers.response_parsing import (
    error_code as _error_code,
)
from app.providers.response_parsing import (
    error_status as _error_status,
)
from app.providers.response_parsing import (
    optional_decimal as _optional_decimal,
)
from app.providers.response_parsing import (
    optional_int as _optional_int,
)
from app.providers.response_parsing import (
    optional_string as _optional_string,
)
from app.providers.response_parsing import (
    parse_content as _parse_content,
)
from app.providers.response_parsing import (
    parse_json as _parse_json,
)
from app.providers.response_parsing import (
    required_json_path as _required_json_path,
)

_TERMINAL_STATUSES = {
    "SUCCEEDED",
    "FAILED",
    "CANCELLED",
    "QUEUED",
    "RUNNING",
    "SUBMITTED",
}
_UNSET = object()


class CustomHttpProviderAdapter(ProviderAdapter):
    """Execute user-defined JSON APIs without loading vendor-specific code."""

    supported_model_types = frozenset({ModelType.LLM, ModelType.IMAGE, ModelType.VIDEO})
    adapter_version = "1.0.0"
    capability_version = "custom-http-v1"
    uses_protocol_config = True
    query_requires_credentials = True
    supports_reference_data_urls = True
    max_inline_reference_bytes = 5 * 1024 * 1024

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def test_connection(self, request: ProviderTestRequest) -> ProviderTestOutcome:
        try:
            protocol = parse_protocol_config(
                request.protocol_config,
                request.model_type,
            )
            test = protocol.test
            structured_llm_test = (
                request.model_type is ModelType.LLM
                and protocol.method in {"POST", "PUT", "PATCH"}
                and not (
                    test and ("url" in test.model_fields_set or "body" in test.model_fields_set)
                )
            )
            variables = self._variables(
                request.model_name,
                request.api_key,
                system_prompt=("You are a model connectivity test. Return JSON only."),
                user_prompt='Return exactly {"ok":true} and nothing else.',
                messages=[
                    {
                        "role": "system",
                        "content": ("You are a model connectivity test. Return JSON only."),
                    },
                    {
                        "role": "user",
                        "content": 'Return exactly {"ok":true} and nothing else.',
                    },
                ],
                task="connection_test",
            )
            url = render_template(
                test.url if test and test.url else protocol.endpoint_url,
                variables,
            )
            if not isinstance(url, str):
                raise ProtocolConfigError("测试 URL 模板必须渲染为字符串")
            method = test.method if test and test.method is not None else protocol.method
            auth = test.auth if test and test.auth is not None else protocol.auth
            headers = build_auth_headers(
                auth,
                request.api_key,
                variables,
                {**protocol.headers, **(test.headers if test else {})},
            )
            payload = (
                render_template(test.body, variables)
                if test and "body" in test.model_fields_set
                else (
                    render_template(protocol.request_template, variables)
                    if structured_llm_test
                    else ({} if method in {"POST", "PUT", "PATCH"} else None)
                )
            )
            content = self._json_bytes(payload)
            if content is not None:
                headers.setdefault("Content-Type", "application/json")
            url = add_query_auth(url, auth, request.api_key)
            async with SafeHttpClient(self.settings) as client:
                response = await client.request(
                    method,
                    url,
                    headers=headers,
                    content=content,
                )
            accepted = (
                set(test.accepted_statuses)
                if test
                else (
                    set(range(200, 300))
                    if structured_llm_test
                    else {*range(200, 300), 400, 405, 422}
                )
            )
            if response.status_code in accepted:
                if structured_llm_test:
                    body = _parse_json(response.content)
                    mapping = protocol.response_mapping
                    content_value = _required_json_path(
                        body,
                        mapping.content_path,
                        "连接测试响应缺少模型输出",
                    )
                    _parse_content(
                        content_value,
                        finish_reason=_optional_string(
                            body,
                            mapping.finish_reason_path,
                        ),
                    )
                return ProviderTestOutcome(
                    succeeded=True,
                    latency_ms=response.latency_ms,
                    message=("HTTP 与结构化 JSON 输出测试通过" if structured_llm_test else None),
                )
            body = self._try_json(response.content)
            return ProviderTestOutcome(
                succeeded=False,
                error_code=_error_code(response.status_code),
                message=provider_error_message(
                    body,
                    protocol.response_mapping,
                    f"自定义接口连接失败（HTTP {response.status_code}）",
                ),
            )
        except ProtocolConfigError as exc:
            return ProviderTestOutcome(
                succeeded=False,
                error_code=ErrorCode.MODEL_CONFIG_INVALID,
                message=str(exc),
            )
        except AppError as exc:
            return ProviderTestOutcome(
                succeeded=False,
                latency_ms=None,
                error_code=exc.error_code,
                message=exc.message,
            )
        except UnsafeUrlError:
            return ProviderTestOutcome(
                succeeded=False,
                error_code=ErrorCode.PROVIDER_BASE_URL_INVALID,
                message="接口 URL 不安全或格式无效",
            )
        except ProviderResponseTooLarge:
            return ProviderTestOutcome(
                succeeded=False,
                error_code=ErrorCode.PROVIDER_TASK_FAILED,
                message="接口响应体超过安全上限",
            )
        except (TimeoutError, OSError):
            return ProviderTestOutcome(
                succeeded=False,
                error_code=ErrorCode.PROVIDER_TIMEOUT_UNKNOWN,
                message="自定义接口连接超时或不可用",
            )

    async def generate_json(self, request: LLMRequest) -> LLMResult:
        protocol = parse_protocol_config(request.protocol_config, ModelType.LLM)
        variables = self._variables(
            request.model_name,
            request.api_key,
            system_prompt=request.system_prompt,
            user_prompt=request.user_prompt,
            messages=[
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            task=request.task,
            metadata=request.metadata,
        )
        response = await self._execute(
            protocol=protocol,
            url=protocol.endpoint_url,
            method=protocol.method,
            auth=protocol.auth,
            variables=variables,
            api_key=request.api_key,
            operation="语言模型调用",
        )
        body = _parse_json(response.content)
        mapping = protocol.response_mapping
        content_value = _required_json_path(
            body,
            mapping.content_path,
            "自定义接口响应缺少模型输出",
        )
        finish_reason = _optional_string(body, mapping.finish_reason_path)
        amount = _optional_decimal(body, mapping.cost_path)
        return LLMResult(
            content=_parse_content(
                content_value,
                finish_reason=finish_reason,
            ),
            model_name=(_optional_string(body, mapping.model_name_path) or request.model_name),
            request_id=_optional_string(body, mapping.request_id_path),
            finish_reason=finish_reason,
            usage=LLMUsage(
                input_tokens=_optional_int(body, mapping.input_tokens_path),
                output_tokens=_optional_int(body, mapping.output_tokens_path),
                amount=amount,
                currency=_optional_string(body, mapping.currency_path),
                source="PROVIDER_REPORTED" if amount is not None else None,
                price_version="provider-reported" if amount is not None else None,
            ),
        )

    async def generate_image(self, request: ImageRequest) -> ImageResult:
        protocol = parse_protocol_config(request.protocol_config, ModelType.IMAGE)
        variables = self._variables(
            request.model_name,
            request.api_key,
            prompt=request.prompt,
            metadata=request.metadata,
        )
        response = await self._execute(
            protocol=protocol,
            url=protocol.endpoint_url,
            method=protocol.method,
            auth=protocol.auth,
            variables=variables,
            api_key=request.api_key,
            operation="图片生成",
            max_bytes=self.settings.provider_max_download_bytes,
        )
        content_type = _content_type(response)
        if content_type.startswith("image/"):
            return ImageResult(
                content=response.content,
                mime_type=content_type,
                usage=MediaUsage(image_count=1),
            )

        body = _parse_json(response.content)
        mapping = protocol.response_mapping
        mime_type = _optional_string(body, mapping.mime_type_path) or mapping.default_mime_type
        if mapping.image_base64_path:
            encoded = _required_json_path(
                body,
                mapping.image_base64_path,
                "自定义接口未返回有效图片 Base64",
            )
            if not isinstance(encoded, str) or not encoded.strip():
                raise AppError(
                    502,
                    ErrorCode.AI_OUTPUT_INVALID,
                    "自定义接口未返回有效图片 Base64",
                )
            if encoded.startswith("data:") and "," in encoded:
                metadata, encoded = encoded.split(",", 1)
                mime_type = metadata[5:].split(";")[0] or mime_type
            try:
                image_bytes = base64.b64decode(encoded, validate=True)
            except (ValueError, TypeError) as exc:
                raise AppError(
                    502,
                    ErrorCode.AI_OUTPUT_INVALID,
                    "自定义接口返回的图片 Base64 无效",
                ) from exc
        else:
            image_url = _required_json_path(
                body,
                mapping.image_url_path,
                "自定义接口未返回图片 URL",
            )
            if not isinstance(image_url, str) or not image_url.strip():
                raise AppError(
                    502,
                    ErrorCode.AI_OUTPUT_INVALID,
                    "自定义接口未返回图片 URL",
                )
            download_url = urljoin(protocol.endpoint_url, image_url)
            headers = build_auth_headers(
                protocol.auth if mapping.download_with_auth else None,
                request.api_key,
                variables,
                {**protocol.headers, **mapping.download_headers},
            )
            try:
                async with SafeHttpClient(self.settings) as client:
                    image_response = await client.get(
                        add_query_auth(
                            download_url,
                            protocol.auth if mapping.download_with_auth else None,
                            request.api_key,
                        ),
                        headers=headers,
                        max_bytes=self.settings.provider_max_download_bytes,
                    )
            except UnsafeUrlError as exc:
                raise AppError(
                    422,
                    ErrorCode.PROVIDER_BASE_URL_INVALID,
                    "图片下载地址不安全",
                ) from exc
            if image_response.status_code >= 400:
                raise AppError(
                    502,
                    ErrorCode.PROVIDER_TASK_FAILED,
                    "自定义接口图片下载失败",
                )
            image_bytes = image_response.content
            mime_type = _content_type(image_response) or mime_type
        amount = _optional_decimal(body, mapping.cost_path)
        return ImageResult(
            content=image_bytes,
            mime_type=mime_type,
            request_id=_optional_string(body, mapping.request_id_path),
            usage=MediaUsage(
                image_count=1,
                amount=amount,
                currency=_optional_string(body, mapping.currency_path),
                source="PROVIDER_REPORTED" if amount is not None else None,
                price_version="provider-reported" if amount is not None else None,
            ),
        )

    async def submit_video(self, request: VideoSubmitRequest) -> VideoSubmitResult:
        protocol = parse_protocol_config(request.protocol_config, ModelType.VIDEO)
        video = protocol.video
        if video is None:
            raise AppError(
                422,
                ErrorCode.MODEL_CONFIG_INVALID,
                "视频模型缺少异步查询协议",
            )
        self._validate_video_duration(video, request.duration_sec, request.model_name)
        variables = self._variables(
            request.model_name,
            request.api_key,
            prompt=request.prompt,
            duration_sec=self._duration_value(request.duration_sec),
            aspect_ratio=request.aspect_ratio,
            reference_media=request.reference_media,
            metadata=request.metadata,
        )
        payload = render_template(protocol.request_template, variables)
        payload = apply_media_mappings(
            payload,
            protocol.media_mappings,
            {
                "first_frame": request.first_frame,
                "last_frame": request.last_frame,
                "reference_images": request.reference_images,
                "reference_videos": request.reference_videos,
                "reference_audios": request.reference_audios,
                "reference_media": request.reference_media,
            },
        )
        response = await self._execute(
            protocol=protocol,
            url=protocol.submit_url(),
            method=protocol.method,
            auth=protocol.auth,
            variables=variables,
            api_key=request.api_key,
            operation="视频任务提交",
            accepted_success_statuses=False,
            payload_override=payload,
        )
        body = _parse_json(response.content)
        task_id = _required_json_path(
            body,
            video.task_id_path,
            "视频接口未返回任务 ID",
        )
        if task_id is None or not str(task_id).strip():
            raise AppError(
                502,
                ErrorCode.AI_OUTPUT_INVALID,
                "视频接口未返回任务 ID",
            )
        if not isinstance(body, dict):
            raise AppError(
                502,
                ErrorCode.AI_OUTPUT_INVALID,
                "视频提交响应的 JSON 顶层必须是对象",
            )
        status = extract_json_path(body, video.status_path)
        return VideoSubmitResult(
            provider_task_id=str(task_id),
            status=str(status or "SUBMITTED").upper(),
            response_payload=body,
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
        del base_url
        try:
            protocol = parse_protocol_config(protocol_config, ModelType.VIDEO)
            video = protocol.video
            if video is None:
                raise ProtocolConfigError("视频模型缺少异步查询协议")
            key = api_key or ""
            resolved_model_name = model_name or ""
            variables = self._variables(
                resolved_model_name,
                key,
                task_id=provider_task_id,
            )
            url = render_template(video.query_url, variables)
            if not isinstance(url, str):
                raise ProtocolConfigError("视频查询 URL 模板必须渲染为字符串")
            auth = video.query_auth if video.query_auth is not None else protocol.auth
            headers = build_auth_headers(
                auth,
                key,
                variables,
                {**protocol.headers, **video.query_headers},
            )
            payload = (
                render_template(video.query_request_template, variables)
                if video.query_request_template is not None
                else None
            )
            content = self._json_bytes(payload)
            if content is not None:
                headers.setdefault("Content-Type", "application/json")
            url = add_query_auth(url, auth, key)
            async with SafeHttpClient(self.settings) as client:
                response = await client.request(
                    video.query_method,
                    url,
                    headers=headers,
                    content=content,
                )
            body = self._try_json(response.content)
            mapping = protocol.response_mapping
            if response.status_code >= 400:
                message = provider_error_message(
                    body,
                    mapping,
                    f"视频任务查询失败（HTTP {response.status_code}）",
                    path_override=video.error_message_path,
                )
                if response.status_code == 429 or response.status_code >= 500:
                    return VideoQueryResult(
                        status="UNKNOWN",
                        result_payload=body if isinstance(body, dict) else None,
                        error_code=_error_code(response.status_code),
                        error_message=message,
                    )
                return VideoQueryResult(
                    status="FAILED",
                    result_payload=body if isinstance(body, dict) else None,
                    error_code=_error_code(response.status_code),
                    error_message=message,
                )
            if not isinstance(body, dict):
                raise ProtocolConfigError("视频查询响应必须是 JSON 对象")
            raw_status = extract_json_path(body, video.status_path, required=True)
            mapped = video.status_mapping.get(str(raw_status).strip().lower())
            if mapped is None:
                return VideoQueryResult(
                    status="UNKNOWN",
                    result_payload=body,
                    error_message=f"未映射的视频状态: {raw_status}",
                )
            normalized = mapped.upper()
            if normalized not in _TERMINAL_STATUSES:
                raise ProtocolConfigError(f"视频状态映射值无效: {normalized}")
            result_url = None
            if normalized == "SUCCEEDED":
                if not video.result_url_path:
                    raise ProtocolConfigError("视频成功状态缺少 result_url_path")
                result_url = extract_json_path(
                    body,
                    video.result_url_path,
                    required=True,
                )
                if not isinstance(result_url, str) or not result_url.strip():
                    raise ProtocolConfigError("视频查询成功但未返回结果 URL")
                result_url = urljoin(url, result_url)
            error_message = (
                provider_error_message(
                    body,
                    mapping,
                    "视频生成失败",
                    path_override=video.error_message_path,
                )
                if normalized == "FAILED"
                else None
            )
            download_headers = build_auth_headers(
                auth if video.download_with_auth else None,
                key,
                variables,
                {
                    **protocol.headers,
                    **video.query_headers,
                    **video.download_headers,
                },
            )
            return VideoQueryResult(
                status=normalized,
                result_url=result_url,
                result_payload=body,
                error_code=(ErrorCode.PROVIDER_TASK_FAILED if normalized == "FAILED" else None),
                error_message=error_message,
                download_headers=download_headers or None,
            )
        except ProtocolConfigError as exc:
            return VideoQueryResult(
                status="FAILED",
                error_code=ErrorCode.MODEL_CONFIG_INVALID,
                error_message=str(exc),
            )
        except UnsafeUrlError:
            return VideoQueryResult(
                status="FAILED",
                error_code=ErrorCode.PROVIDER_BASE_URL_INVALID,
                error_message="视频查询 URL 不安全或格式无效",
            )
        except ProviderResponseTooLarge:
            return VideoQueryResult(
                status="UNKNOWN",
                error_code=ErrorCode.PROVIDER_TASK_FAILED,
                error_message="视频查询响应体超过安全上限",
            )
        except (TimeoutError, OSError):
            return VideoQueryResult(status="UNKNOWN")
        except AppError as exc:
            return VideoQueryResult(
                status="FAILED",
                error_code=exc.error_code,
                error_message=exc.message,
            )

    async def _execute(
        self,
        *,
        protocol: GenericProtocolConfig,
        url: str,
        method: str,
        auth,
        variables: dict[str, Any],
        api_key: str,
        operation: str,
        max_bytes: int | None = None,
        accepted_success_statuses: bool = True,
        payload_override: Any = _UNSET,
    ) -> SafeHttpResponse:
        rendered_url = render_template(url, variables)
        if not isinstance(rendered_url, str):
            raise AppError(
                422,
                ErrorCode.MODEL_CONFIG_INVALID,
                "接口 URL 模板必须渲染为字符串",
            )
        payload = (
            render_template(protocol.request_template, variables)
            if payload_override is _UNSET
            else payload_override
        )
        content = self._json_bytes(payload)
        headers = build_auth_headers(auth, api_key, variables, protocol.headers)
        if content is not None:
            headers.setdefault("Content-Type", "application/json")
        rendered_url = add_query_auth(rendered_url, auth, api_key)
        try:
            async with SafeHttpClient(self.settings) as client:
                response = await client.request(
                    method,
                    rendered_url,
                    headers=headers,
                    content=content,
                    max_bytes=max_bytes,
                )
        except UnsafeUrlError as exc:
            raise AppError(
                422,
                ErrorCode.PROVIDER_BASE_URL_INVALID,
                f"{operation} URL 不安全或格式无效",
            ) from exc
        except ProviderResponseTooLarge as exc:
            raise AppError(
                502,
                ErrorCode.PROVIDER_TASK_FAILED,
                f"{operation}响应体超过安全上限",
            ) from exc
        except ProviderProtocolError as exc:
            raise AppError(
                502,
                ErrorCode.PROVIDER_TASK_FAILED,
                f"{operation}响应协议异常",
                retryable=True,
            ) from exc
        except (TimeoutError, OSError) as exc:
            raise AppError(
                504,
                ErrorCode.PROVIDER_TIMEOUT_UNKNOWN,
                f"{operation}超时或网络不可用",
                retryable=True,
            ) from exc
        if response.status_code >= 400:
            body = self._try_json(response.content)
            raise AppError(
                _error_status(response.status_code),
                _error_code(response.status_code),
                provider_error_message(
                    body,
                    protocol.response_mapping,
                    f"{operation}失败（HTTP {response.status_code}）",
                ),
                details={"provider_status_code": response.status_code},
                retryable=response.status_code == 429 or response.status_code >= 500,
            )
        if accepted_success_statuses and not 200 <= response.status_code < 300:
            raise AppError(
                502,
                ErrorCode.PROVIDER_TASK_FAILED,
                f"{operation}返回了意外状态码 {response.status_code}",
            )
        return response

    @staticmethod
    def _json_bytes(payload: Any) -> bytes | None:
        if payload is None:
            return None
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    @staticmethod
    def _try_json(content: bytes) -> Any:
        try:
            return json.loads(content)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None

    @staticmethod
    def _variables(
        model_name: str,
        api_key: str,
        **values: Any,
    ) -> dict[str, Any]:
        return {
            "model_name": model_name,
            "api_key": api_key,
            "prompt": "",
            "system_prompt": "",
            "user_prompt": "",
            "messages": [],
            "duration_sec": 0,
            "aspect_ratio": "9:16",
            "reference_media": [],
            "task_id": "",
            "task": "",
            "metadata": {},
            **values,
        }

    @staticmethod
    def _validate_video_duration(video, duration_sec: Decimal, model_name: str) -> None:
        video.validate_duration(duration_sec, model_name)

    @staticmethod
    def _duration_value(duration_sec: Decimal) -> int | float:
        integral = duration_sec.to_integral_value()
        return int(duration_sec) if duration_sec == integral else float(duration_sec)

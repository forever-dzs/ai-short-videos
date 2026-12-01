"""ModelConfig 业务规则。"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.constants import ModelTestResultStatus, ModelType
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError, ResourceNotFound
from app.core.safe_http import UnsafeUrlError, validate_base_url
from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.db.models.user import ModelConfig
from app.modules.model_configs.repository import ModelConfigRepository
from app.modules.model_configs.schemas import (
    ModelConfigCreate,
    ModelConfigDraftTest,
    ModelConfigOut,
    ModelConfigUpdate,
    ModelTestResultOut,
)
from app.providers.base import ProviderTestOutcome, ProviderTestRequest
from app.providers.generic_config import (
    ProtocolConfigError,
    parse_protocol_config,
    validate_protocol_urls,
)
from app.providers.registry import ProviderRegistry
from app.utils.datetime import utc_now


class ModelConfigService:
    """API Key 只在加密/解密边界出现，DTO 永远只返回掩码。"""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        providers: ProviderRegistry,
    ) -> None:
        self.session = session
        self.settings = settings
        self.providers = providers
        self.repository = ModelConfigRepository(session)

    async def list(
        self,
        user_id: uuid.UUID,
        *,
        model_type: ModelType | None,
        offset: int,
        limit: int,
        include_internal: bool = True,
    ) -> tuple[list[ModelConfigOut], int]:
        rows, total = await self.repository.list(
            user_id,
            model_type=model_type.value if model_type else None,
            offset=offset,
            limit=limit,
            include_internal=include_internal,
        )
        return [self._to_out(row) for row in rows], total

    async def get(self, config_id: uuid.UUID, user_id: uuid.UUID) -> ModelConfigOut:
        return self._to_out(await self._load(config_id, user_id))

    async def create(
        self,
        user_id: uuid.UUID,
        payload: ModelConfigCreate,
    ) -> ModelConfigOut:
        if payload.is_default:
            raise AppError(
                422,
                ErrorCode.MODEL_CONFIG_INVALID,
                "请先保存并测试成功，再启用该模型配置",
            )
        base_url, protocol_config = await self._validate_configuration(
            provider=payload.provider,
            model_type=payload.model_type,
            model_name=payload.model_name,
            base_url=payload.base_url,
            protocol_config=payload.protocol_config,
        )
        config = ModelConfig(
            user_id=user_id,
            provider=payload.provider,
            model_type=payload.model_type.value,
            model_name=payload.model_name,
            base_url=base_url,
            api_key_encrypted=encrypt_secret(payload.api_key, self.settings),
            protocol_config=protocol_config,
            enabled=False,
            is_default=False,
        )
        await self.repository.add(config)
        await self._commit()
        return self._to_out(config)

    async def test_and_create(
        self,
        user_id: uuid.UUID,
        payload: ModelConfigCreate,
    ) -> ModelConfigOut:
        base_url, protocol_config = await self._validate_configuration(
            provider=payload.provider,
            model_type=payload.model_type,
            model_name=payload.model_name,
            base_url=payload.base_url,
            protocol_config=payload.protocol_config,
        )
        outcome = await self._run_provider_test(
            provider=payload.provider,
            model_type=payload.model_type,
            model_name=payload.model_name,
            base_url=base_url,
            api_key=payload.api_key,
            protocol_config=protocol_config,
        )
        self._raise_for_failed_test(outcome)

        config = ModelConfig(
            user_id=user_id,
            provider=payload.provider,
            model_type=payload.model_type.value,
            model_name=payload.model_name,
            base_url=base_url,
            api_key_encrypted=encrypt_secret(payload.api_key, self.settings),
            protocol_config=protocol_config,
            enabled=False,
            is_default=False,
            last_test_status=ModelTestResultStatus.SUCCEEDED.value,
            last_test_latency_ms=outcome.latency_ms,
            last_test_error_code=None,
            last_tested_at=utc_now(),
        )
        await self.repository.add(config)
        if payload.enabled or payload.is_default:
            await self.repository.lock_user(user_id)
            await self.repository.clear_enabled(
                user_id,
                payload.model_type.value,
                exclude_id=config.id,
            )
            config.enabled = True
            config.is_default = True
        await self._commit()
        return self._to_out(config)

    async def update(
        self,
        config_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ModelConfigUpdate,
    ) -> ModelConfigOut:
        config = await self._load(config_id, user_id)
        values = payload.model_dump(exclude_unset=True)
        if "model_type" in values and values["model_type"] is not None:
            values["model_type"] = values["model_type"].value
        connection_changed = False
        new_api_key: str | None = None
        if "api_key" in values:
            api_key = values.pop("api_key")
            if api_key:
                try:
                    current_key = decrypt_secret(
                        config.api_key_encrypted,
                        self.settings,
                    )
                except ValueError:
                    current_key = None
                if api_key != current_key:
                    new_api_key = api_key
                    connection_changed = True
        for field in (
            "provider",
            "model_type",
            "model_name",
            "base_url",
            "protocol_config",
        ):
            if field in values and values[field] != getattr(config, field):
                connection_changed = True

        provider = values.get("provider", config.provider)
        model_type_value = values.get("model_type", config.model_type)
        model_name = values.get("model_name", config.model_name)
        base_url = values.get("base_url", config.base_url)
        protocol_config = values.get("protocol_config", config.protocol_config)
        base_url, protocol_config = await self._validate_configuration(
            provider=provider,
            model_type=ModelType(model_type_value),
            model_name=model_name,
            base_url=base_url,
            protocol_config=protocol_config,
        )
        values["base_url"] = base_url
        values["protocol_config"] = protocol_config
        if new_api_key is not None:
            config.api_key_encrypted = encrypt_secret(new_api_key, self.settings)

        if payload.is_default is True:
            values["enabled"] = True
        if connection_changed:
            self._clear_test_state(config)
            values["enabled"] = False
            values["is_default"] = False

        enabled = values.get("enabled", config.enabled)
        if enabled:
            if not connection_changed and (
                config.last_test_status != ModelTestResultStatus.SUCCEEDED.value
            ):
                raise AppError(
                    422,
                    ErrorCode.MODEL_CONFIG_INVALID,
                    "模型配置需测试成功后才能启用",
                )
            await self.repository.lock_user(user_id)
            await self.repository.clear_enabled(
                user_id,
                model_type_value,
                exclude_id=config.id,
            )
            values["enabled"] = True
            values["is_default"] = True
        else:
            values["enabled"] = False
            values["is_default"] = False
        for field, value in values.items():
            if field in {"base_url", "protocol_config"} or value is not None:
                setattr(config, field, value)
        await self._commit()
        return self._to_out(config)

    async def test_and_update(
        self,
        config_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ModelConfigUpdate,
    ) -> ModelConfigOut:
        config = await self._load(config_id, user_id)
        values = payload.model_dump(exclude_unset=True)
        if "model_type" in values and values["model_type"] is not None:
            values["model_type"] = values["model_type"].value

        provider = values.get("provider", config.provider)
        model_type_value = values.get("model_type", config.model_type)
        model_type = ModelType(model_type_value)
        model_name = values.get("model_name", config.model_name)
        base_url = values.get("base_url", config.base_url)
        protocol_config = values.get("protocol_config", config.protocol_config)
        base_url, protocol_config = await self._validate_configuration(
            provider=provider,
            model_type=model_type,
            model_name=model_name,
            base_url=base_url,
            protocol_config=protocol_config,
        )

        api_key = values.pop("api_key", None)
        if not api_key:
            try:
                api_key = decrypt_secret(config.api_key_encrypted, self.settings)
            except ValueError as exc:
                raise AppError(
                    422,
                    ErrorCode.MODEL_CONFIG_INVALID,
                    "模型凭证无法解密，请重新保存 API Key",
                ) from exc

        outcome = await self._run_provider_test(
            provider=provider,
            model_type=model_type,
            model_name=model_name,
            base_url=base_url,
            api_key=api_key,
            protocol_config=protocol_config,
        )
        self._raise_for_failed_test(outcome)

        config.provider = provider
        config.model_type = model_type.value
        config.model_name = model_name
        config.base_url = base_url
        config.protocol_config = protocol_config
        if api_key and "api_key" in payload.model_fields_set and payload.api_key:
            config.api_key_encrypted = encrypt_secret(api_key, self.settings)
        config.last_test_status = ModelTestResultStatus.SUCCEEDED.value
        config.last_test_latency_ms = outcome.latency_ms
        config.last_test_error_code = None
        config.last_tested_at = utc_now()

        enabled = values.get("enabled")
        if enabled is None:
            enabled = config.enabled
        if values.get("is_default") is True:
            enabled = True
        if payload.is_default is False and values.get("enabled") is None:
            enabled = False
        if enabled:
            await self.repository.lock_user(user_id)
            await self.repository.clear_enabled(
                user_id,
                model_type.value,
                exclude_id=config.id,
            )
            config.enabled = True
            config.is_default = True
        else:
            config.enabled = False
            config.is_default = False
        await self._commit()
        return self._to_out(config)

    async def delete(self, config_id: uuid.UUID, user_id: uuid.UUID) -> ModelConfigOut:
        config = await self._load(config_id, user_id)
        config.deleted_at = utc_now()
        config.is_default = False
        await self._commit()
        return self._to_out(config)

    async def test(self, config_id: uuid.UUID, user_id: uuid.UUID) -> ModelTestResultOut:
        config = await self._load(config_id, user_id)
        try:
            api_key = decrypt_secret(config.api_key_encrypted, self.settings)
        except ValueError:
            outcome = self._failed_outcome(
                ErrorCode.MODEL_CONFIG_INVALID,
                "模型凭证无法解密，请重新保存 API Key",
            )
        else:
            outcome = await self._run_provider_test(
                provider=config.provider,
                model_type=ModelType(config.model_type),
                model_name=config.model_name,
                base_url=config.base_url,
                api_key=api_key,
                protocol_config=config.protocol_config,
            )
        tested_at = utc_now()
        config.last_test_status = (
            ModelTestResultStatus.SUCCEEDED.value
            if outcome.succeeded
            else ModelTestResultStatus.FAILED.value
        )
        config.last_test_latency_ms = outcome.latency_ms
        config.last_test_error_code = outcome.error_code
        config.last_tested_at = tested_at
        await self._commit()
        return ModelTestResultOut(
            status=config.last_test_status,
            latency_ms=outcome.latency_ms,
            provider=config.provider,
            model_name=config.model_name,
            error_code=outcome.error_code,
            message=outcome.message,
            tested_at=tested_at,
        )

    async def test_draft(
        self,
        user_id: uuid.UUID,
        payload: ModelConfigDraftTest,
    ) -> ModelTestResultOut:
        api_key = payload.api_key
        if api_key is None and payload.model_config_id is not None:
            config = await self._load(payload.model_config_id, user_id)
            try:
                api_key = decrypt_secret(config.api_key_encrypted, self.settings)
            except ValueError:
                api_key = None
        if api_key is None:
            raise AppError(
                422,
                ErrorCode.MODEL_CONFIG_INVALID,
                "请输入 API Key",
            )
        try:
            base_url, protocol_config = await self._validate_configuration(
                provider=payload.provider,
                model_type=payload.model_type,
                model_name=payload.model_name,
                base_url=payload.base_url,
                protocol_config=payload.protocol_config,
            )
        except AppError as exc:
            outcome = self._failed_outcome(exc.error_code, exc.message)
        else:
            outcome = await self._run_provider_test(
                provider=payload.provider,
                model_type=payload.model_type,
                model_name=payload.model_name,
                base_url=base_url,
                api_key=api_key,
                protocol_config=protocol_config,
            )
        tested_at = utc_now()
        return ModelTestResultOut(
            status=(
                ModelTestResultStatus.SUCCEEDED.value
                if outcome.succeeded
                else ModelTestResultStatus.FAILED.value
            ),
            latency_ms=outcome.latency_ms,
            provider=payload.provider,
            model_name=payload.model_name,
            error_code=outcome.error_code,
            message=outcome.message,
            tested_at=tested_at,
        )

    async def _load(self, config_id: uuid.UUID, user_id: uuid.UUID) -> ModelConfig:
        config = await self.repository.get(config_id, user_id)
        if config is None:
            raise ResourceNotFound("模型配置不存在")
        return config

    async def _run_provider_test(
        self,
        *,
        provider: str,
        model_type: ModelType,
        model_name: str,
        base_url: str | None,
        api_key: str,
        protocol_config: dict[str, Any] | None,
    ) -> ProviderTestOutcome:
        try:
            registration = self.providers.get_registration(provider)
            adapter = self.providers.get_for_model_type(provider, model_type)
            if not registration.supports_connection_test:
                raise AppError(
                    422,
                    ErrorCode.PROVIDER_TEST_UNSUPPORTED,
                    "该 Provider 暂不支持连通性测试",
                )
            if adapter.requires_base_url:
                if not base_url:
                    raise UnsafeUrlError("Provider 必须配置 Base URL")
                base_url = await validate_base_url(base_url, self.settings)
            return await adapter.test_connection(
                ProviderTestRequest(
                    provider=provider,
                    model_type=model_type,
                    model_name=model_name,
                    api_key=api_key,
                    base_url=base_url,
                    protocol_config=protocol_config,
                )
            )
        except AppError as exc:
            return self._failed_outcome(exc.error_code, exc.message)
        except UnsafeUrlError:
            return self._failed_outcome(
                ErrorCode.PROVIDER_BASE_URL_INVALID,
                "Base URL 不安全或格式无效",
            )
        except (TimeoutError, OSError):
            return self._failed_outcome(
                ErrorCode.PROVIDER_TIMEOUT_UNKNOWN,
                "Provider 连接超时或不可用",
            )
        except ValueError:
            return self._failed_outcome(
                ErrorCode.MODEL_CONFIG_INVALID,
                "模型凭证无法解密，请重新保存 API Key",
            )

    async def _validate_configuration(
        self,
        *,
        provider: str,
        model_type: ModelType,
        model_name: str | None = None,
        base_url: str | None,
        protocol_config: dict[str, Any] | None,
    ) -> tuple[str | None, dict[str, Any] | None]:
        registration = self.providers.get_registration(provider)
        if model_type not in registration.supported_model_types:
            raise AppError(
                422,
                ErrorCode.UNSUPPORTED_PROVIDER,
                f"Provider {provider} 不支持 {model_type.value}",
            )
        if model_name is not None and not model_name.strip():
            raise AppError(
                422,
                ErrorCode.MODEL_CONFIG_INVALID,
                "模型名称不能为空",
            )
        if registration.uses_protocol_config:
            try:
                protocol = parse_protocol_config(protocol_config, model_type)
                if model_name:
                    await validate_protocol_urls(
                        protocol,
                        self.settings,
                        model_name=model_name,
                    )
            except ProtocolConfigError as exc:
                raise AppError(
                    422,
                    ErrorCode.MODEL_CONFIG_INVALID,
                    str(exc),
                ) from exc
            except UnsafeUrlError as exc:
                raise AppError(
                    422,
                    ErrorCode.PROVIDER_BASE_URL_INVALID,
                    "接口 URL 不安全或格式无效",
                ) from exc
            return None, protocol.model_dump(mode="json", exclude_none=True)
        if protocol_config is not None:
            raise AppError(
                422,
                ErrorCode.MODEL_CONFIG_INVALID,
                "协议参数仅适用于自定义 HTTP 接口",
            )
        if registration.adapter.requires_base_url:
            if not base_url:
                raise AppError(
                    422,
                    ErrorCode.MODEL_CONFIG_INVALID,
                    "该 Provider 必须配置 Base URL",
                )
            return await validate_base_url(base_url, self.settings), None
        return base_url, None

    @staticmethod
    def _clear_test_state(config: ModelConfig) -> None:
        config.last_test_status = None
        config.last_test_latency_ms = None
        config.last_test_error_code = None
        config.last_tested_at = None

    @staticmethod
    def _failed_outcome(
        error_code: str,
        message: str,
    ) -> ProviderTestOutcome:
        return ProviderTestOutcome(
            succeeded=False,
            error_code=error_code,
            message=message,
        )

    @staticmethod
    def _raise_for_failed_test(outcome: ProviderTestOutcome) -> None:
        if outcome.succeeded:
            return
        error_code = outcome.error_code or ErrorCode.MODEL_CONFIG_INVALID
        status_code = {
            ErrorCode.PROVIDER_RATE_LIMITED: 429,
            ErrorCode.PROVIDER_TIMEOUT_UNKNOWN: 504,
            ErrorCode.PROVIDER_TASK_FAILED: 502,
        }.get(error_code, 422)
        raise AppError(
            status_code,
            error_code,
            outcome.message or "连接测试失败",
        )

    async def _commit(self) -> None:
        try:
            await self.repository.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise AppError(
                409,
                ErrorCode.RESOURCE_STATE_CONFLICT,
                "默认模型已被其他请求修改，请刷新后重试",
                retryable=True,
            ) from exc

    def _to_out(self, config: ModelConfig) -> ModelConfigOut:
        try:
            masked = mask_secret(decrypt_secret(config.api_key_encrypted, self.settings))
        except ValueError:
            masked = "****"
        supported_video_durations = None
        max_video_duration_sec = None
        if config.model_type == ModelType.VIDEO.value:
            registration = self.providers.get_registration(config.provider)
            durations = None
            if registration.uses_protocol_config and config.protocol_config:
                try:
                    protocol = parse_protocol_config(
                        config.protocol_config,
                        ModelType.VIDEO,
                    )
                except ProtocolConfigError:
                    protocol = None
                if protocol and protocol.video:
                    if protocol.video.supported_durations:
                        durations = tuple(protocol.video.supported_durations)
                    if protocol.video.max_duration_sec is not None:
                        max_video_duration_sec = float(
                            protocol.video.max_duration_sec
                        )
            else:
                durations = registration.adapter.video_supported_durations(
                    config.model_name,
                )
            if durations:
                supported_video_durations = [float(item) for item in durations]
                if max_video_duration_sec is None:
                    max_video_duration_sec = float(max(durations))
        return ModelConfigOut(
            id=config.id,
            provider=config.provider,
            model_type=config.model_type,
            model_name=config.model_name,
            base_url=config.base_url,
            protocol_config=config.protocol_config,
            api_key_masked=masked,
            enabled=config.enabled,
            is_default=config.is_default,
            last_test_status=config.last_test_status,
            last_tested_at=config.last_tested_at,
            supported_video_durations=supported_video_durations,
            max_video_duration_sec=max_video_duration_sec,
            created_at=config.created_at,
            updated_at=config.updated_at,
        )

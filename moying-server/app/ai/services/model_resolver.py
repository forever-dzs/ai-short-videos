"""User ModelConfig resolution for new jobs and immutable Job snapshots."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.pricing.catalog import load_price_catalog
from app.core.config import Settings
from app.core.constants import ModelTestResultStatus, ModelType
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.core.safe_http import UnsafeUrlError, validate_base_url
from app.core.security import decrypt_secret
from app.db.models.user import ModelConfig
from app.providers.base import ProviderAdapter
from app.providers.generic_config import (
    ProtocolConfigError,
    parse_protocol_config,
    validate_protocol_urls,
)
from app.providers.registry import (
    AdapterRegistration,
    ProviderRegistry,
    build_provider_registry,
)

MODEL_SNAPSHOT_VERSION = "1.0"


@dataclass(frozen=True)
class ResolvedLLM:
    config: ModelConfig
    adapter: ProviderAdapter
    api_key: str
    registry: ProviderRegistry
    snapshot_data: dict

    @property
    def snapshot(self) -> dict:
        return dict(self.snapshot_data)

    @property
    def provider(self) -> str:
        return str(self.snapshot_data["provider"])

    @property
    def model_name(self) -> str:
        return str(self.snapshot_data["model_name"])

    @property
    def base_url(self) -> str | None:
        value = self.snapshot_data.get("base_url")
        return str(value) if value else None

    @property
    def protocol_config(self) -> dict | None:
        value = self.snapshot_data.get("protocol_config")
        return dict(value) if isinstance(value, dict) else None


@dataclass(frozen=True)
class ResolvedMediaModel:
    config: ModelConfig
    adapter: ProviderAdapter
    api_key: str
    snapshot_data: dict

    @property
    def snapshot(self) -> dict:
        return dict(self.snapshot_data)

    @property
    def provider(self) -> str:
        return str(self.snapshot_data["provider"])

    @property
    def model_name(self) -> str:
        return str(self.snapshot_data["model_name"])

    @property
    def model_type(self) -> str:
        return str(self.snapshot_data["model_type"])

    @property
    def base_url(self) -> str | None:
        value = self.snapshot_data.get("base_url")
        return str(value) if value else None

    @property
    def protocol_config(self) -> dict | None:
        value = self.snapshot_data.get("protocol_config")
        return dict(value) if isinstance(value, dict) else None


async def resolve_llm_config(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: uuid.UUID,
    model_config_id: uuid.UUID | None,
) -> ResolvedLLM:
    config = await _resolve_new_config(
        session,
        user_id=user_id,
        model_config_id=model_config_id,
        model_type=ModelType.LLM,
    )
    registry = build_provider_registry(settings)
    registration = _registration_for(registry, config, ModelType.LLM)
    await _validate_base_url_for_adapter(config, registration, settings)
    return ResolvedLLM(
        config=config,
        adapter=registration.adapter,
        api_key=decrypt_secret(config.api_key_encrypted, settings),
        registry=registry,
        snapshot_data=_build_snapshot(config, registration, settings),
    )


async def resolve_llm_config_for_job(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: uuid.UUID,
    snapshot: dict,
) -> ResolvedLLM:
    config, registration, executable = await _resolve_snapshot(
        session,
        settings,
        user_id=user_id,
        snapshot=snapshot,
        expected_type=ModelType.LLM,
    )
    return ResolvedLLM(
        config=config,
        adapter=registration.adapter,
        api_key=decrypt_secret(config.api_key_encrypted, settings),
        registry=build_provider_registry(settings),
        snapshot_data=executable,
    )


async def resolve_media_model(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: uuid.UUID,
    model_config_id: uuid.UUID | None,
    model_type: ModelType,
) -> ResolvedMediaModel:
    config = await _resolve_new_config(
        session,
        user_id=user_id,
        model_config_id=model_config_id,
        model_type=model_type,
    )
    registry = build_provider_registry(settings)
    registration = _registration_for(registry, config, model_type)
    await _validate_base_url_for_adapter(config, registration, settings)
    return ResolvedMediaModel(
        config=config,
        adapter=registration.adapter,
        api_key=decrypt_secret(config.api_key_encrypted, settings),
        snapshot_data=_build_snapshot(config, registration, settings),
    )


async def resolve_media_model_for_job(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: uuid.UUID,
    snapshot: dict,
    model_type: ModelType,
) -> ResolvedMediaModel:
    config, registration, executable = await _resolve_snapshot(
        session,
        settings,
        user_id=user_id,
        snapshot=snapshot,
        expected_type=model_type,
    )
    return ResolvedMediaModel(
        config=config,
        adapter=registration.adapter,
        api_key=decrypt_secret(config.api_key_encrypted, settings),
        snapshot_data=executable,
    )


async def _resolve_new_config(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    model_config_id: uuid.UUID | None,
    model_type: ModelType,
) -> ModelConfig:
    filters = [
        ModelConfig.user_id == user_id,
        ModelConfig.model_type == model_type.value,
        ModelConfig.enabled.is_(True),
        ModelConfig.deleted_at.is_(None),
    ]
    if model_config_id is not None:
        filters.append(ModelConfig.id == model_config_id)
        config = await session.scalar(select(ModelConfig).where(*filters))
    else:
        config = await session.scalar(select(ModelConfig).where(*filters).limit(1))
    if config is None:
        raise AppError(
            422,
            ErrorCode.MODEL_CONFIG_REQUIRED,
            f"没有可用的 {model_type.value} 模型配置",
            details={"model_type": model_type.value},
        )
    if config.last_test_status != ModelTestResultStatus.SUCCEEDED.value:
        raise AppError(
            422,
            ErrorCode.MODEL_CONFIG_INVALID,
            "模型配置需测试成功后才能创建任务",
            details={
                "model_config_id": str(config.id),
                "reason": "TEST_REQUIRED",
            },
        )
    return config


async def _resolve_snapshot(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: uuid.UUID,
    snapshot: dict,
    expected_type: ModelType,
) -> tuple[ModelConfig, AdapterRegistration, dict]:
    snapshot_type = snapshot.get("model_type", expected_type.value)
    if snapshot_type != expected_type.value:
        raise AppError(
            422,
            ErrorCode.MODEL_CONFIG_INVALID,
            "任务模型类型与执行入口不一致",
        )
    config_id = snapshot.get("model_config_id")
    if not config_id:
        raise AppError(
            422,
            ErrorCode.MODEL_CONFIG_INVALID,
            "任务缺少模型配置快照",
        )
    try:
        parsed_id = uuid.UUID(str(config_id))
    except ValueError as exc:
        raise AppError(
            422,
            ErrorCode.MODEL_CONFIG_INVALID,
            "任务模型配置快照无效",
        ) from exc
    config = await session.scalar(
        select(ModelConfig).where(
            ModelConfig.id == parsed_id,
            ModelConfig.user_id == user_id,
        )
    )
    if config is None:
        raise AppError(
            422,
            ErrorCode.MODEL_CONFIG_INVALID,
            "任务引用的模型凭证不存在",
        )
    registry = build_provider_registry(settings)
    provider = str(snapshot.get("provider") or config.provider)
    registration = registry.get_registration(provider)
    if expected_type not in registration.supported_model_types:
        raise AppError(
            422,
            ErrorCode.UNSUPPORTED_PROVIDER,
            f"Provider {provider} 不再支持 {expected_type.value}",
        )
    executable = {
        "snapshot_version": snapshot.get("snapshot_version", "legacy"),
        "model_config_id": str(config.id),
        "provider": provider,
        "adapter_version": snapshot.get(
            "adapter_version",
            registration.adapter_version,
        ),
        "capability_version": snapshot.get(
            "capability_version",
            registration.capability_version,
        ),
        "model_type": expected_type.value,
        "model_name": str(snapshot.get("model_name") or config.model_name),
        "base_url": snapshot.get("base_url", config.base_url),
        "protocol_config": snapshot.get("protocol_config", config.protocol_config),
        "supported_model_types": list(snapshot.get("supported_model_types", [])),
        "price_snapshot": snapshot.get("price_snapshot", {}),
    }
    snapshot_capability = snapshot.get("capability_version")
    if snapshot_capability and snapshot_capability != registration.capability_version:
        raise AppError(
            422,
            ErrorCode.MODEL_CONFIG_INVALID,
            "Provider 能力版本已变化，旧任务不能安全执行",
        )
    return config, registration, executable


def _registration_for(
    registry: ProviderRegistry,
    config: ModelConfig,
    model_type: ModelType,
) -> AdapterRegistration:
    registration = registry.get_registration(config.provider)
    if model_type not in registration.supported_model_types:
        raise AppError(
            422,
            ErrorCode.UNSUPPORTED_PROVIDER,
            f"Provider {config.provider} 不支持 {model_type.value}",
        )
    return registration


async def _validate_base_url_for_adapter(
    config: ModelConfig,
    registration: AdapterRegistration,
    settings: Settings,
) -> None:
    if not registration.adapter.requires_base_url:
        if registration.uses_protocol_config:
            try:
                protocol = parse_protocol_config(
                    config.protocol_config,
                    ModelType(config.model_type),
                )
                await validate_protocol_urls(
                    protocol,
                    settings,
                    model_name=config.model_name,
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
        return
    if not config.base_url:
        raise AppError(
            422,
            ErrorCode.MODEL_CONFIG_INVALID,
            "该 Provider 必须配置 Base URL",
        )
    await validate_base_url(config.base_url, settings)


def _build_snapshot(
    config: ModelConfig,
    registration: AdapterRegistration,
    settings: Settings,
) -> dict:
    price_snapshot: dict = {
        "source": "PROVIDER_REPORTED_OR_UNPRICED",
        "price_version": None,
    }
    if config.model_type == ModelType.LLM.value:
        rule = load_price_catalog(settings.model_price_catalog_path).find(
            config.provider,
            config.model_name,
        )
        if rule is not None:
            price_snapshot = {
                "source": "CATALOG",
                "price_version": rule.price_version,
            }
    return {
        "snapshot_version": MODEL_SNAPSHOT_VERSION,
        "model_config_id": str(config.id),
        "provider": config.provider,
        "adapter_version": registration.adapter_version,
        "capability_version": registration.capability_version,
        "model_type": config.model_type,
        "model_name": config.model_name,
        "base_url": config.base_url,
        "protocol_config": config.protocol_config,
        "supported_model_types": sorted(item.value for item in registration.supported_model_types),
        "price_snapshot": price_snapshot,
    }

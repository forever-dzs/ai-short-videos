"""Execution adapter registry for declarative custom HTTP providers."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import Settings
from app.core.constants import ModelType
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.providers.base import ProviderAdapter
from app.providers.custom_http import CustomHttpProviderAdapter
from app.providers.mock import MockProviderAdapter


@dataclass(frozen=True)
class AdapterRegistration:
    provider: str
    adapter: ProviderAdapter
    supported_model_types: frozenset[ModelType]
    adapter_version: str
    capability_version: str
    supports_connection_test: bool
    uses_protocol_config: bool

    @property
    def requires_base_url(self) -> bool:
        return self.adapter.requires_base_url


class ProviderRegistry:
    """Resolve an execution adapter. Users cannot select provider variants."""

    def __init__(self) -> None:
        self._registrations: dict[str, AdapterRegistration] = {}

    def register(self, name: str, adapter: ProviderAdapter) -> None:
        key = name.strip().lower()
        if not key:
            raise ValueError("Provider name cannot be empty")
        if not adapter.supported_model_types:
            raise ValueError(f"Provider {key} has no supported model types")
        self._registrations[key] = AdapterRegistration(
            provider=key,
            adapter=adapter,
            supported_model_types=frozenset(adapter.supported_model_types),
            adapter_version=adapter.adapter_version,
            capability_version=adapter.capability_version,
            supports_connection_test=adapter.supports_connection_test,
            uses_protocol_config=bool(
                getattr(adapter, "uses_protocol_config", False)
            ),
        )

    def get(self, name: str) -> ProviderAdapter:
        return self.get_registration(name).adapter

    def get_registration(self, name: str) -> AdapterRegistration:
        registration = self._registrations.get(name.strip().lower())
        if registration is None:
            raise AppError(
                422,
                ErrorCode.UNSUPPORTED_PROVIDER,
                f"不支持的 Provider: {name}",
            )
        return registration

    def get_for_model_type(
        self,
        name: str,
        model_type: ModelType | str,
    ) -> ProviderAdapter:
        registration = self.get_registration(name)
        try:
            parsed = model_type if isinstance(model_type, ModelType) else ModelType(model_type)
        except ValueError as exc:
            raise AppError(
                422,
                ErrorCode.VALIDATION_ERROR,
                f"不支持的模型类型: {model_type}",
            ) from exc
        if parsed in registration.supported_model_types:
            return registration.adapter
        raise AppError(
            422,
            ErrorCode.UNSUPPORTED_PROVIDER,
            f"Provider {name} 不支持 {parsed.value}",
        )

    @property
    def registered_names(self) -> tuple[str, ...]:
        return tuple(sorted(self._registrations))


def build_provider_registry(settings: Settings) -> ProviderRegistry:
    """Only custom-http is user-configurable. Mock is an internal test provider."""
    registry = ProviderRegistry()
    registry.register("custom-http", CustomHttpProviderAdapter(settings))
    if settings.app_env.lower() != "production":
        registry.register("mock", MockProviderAdapter())
    return registry

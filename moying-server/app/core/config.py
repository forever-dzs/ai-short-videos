"""统一配置入口；业务代码不得绕过 Settings 读取环境变量。"""

import tempfile
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置。开发默认值仅用于本地启动，生产环境必须注入独立密钥。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Moying"
    app_env: str = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"
    secret_key: str = "development-secret-key-change-before-production"
    encryption_key: str = "development-encryption-key-change-before-production"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 1
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    refresh_cookie_secure: bool = False
    refresh_cookie_name: str = "moying_refresh_token"

    database_url: str = "postgresql+asyncpg://moying:moying@localhost:5432/moying"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_timeout: int = 30

    redis_url: str = "redis://localhost:6379/0"
    arq_queue_name: str = "moying"
    job_lease_seconds: int = 90
    job_lease_renew_seconds: int = 25
    job_dispatch_scan_seconds: int = 20

    worker_max_jobs: int = 8
    worker_job_timeout_seconds: int = 3600
    llm_concurrency: int = 8
    image_concurrency: int = 4
    video_concurrency: int = 2
    media_concurrency: int = 2

    minio_endpoint: str = "localhost:9000"
    minio_public_endpoint: str | None = None
    minio_region: str = "us-east-1"
    minio_access_key: str = "minio"
    minio_secret_key: str = "replace_me"
    minio_bucket: str = "moying"
    minio_secure: bool = False
    minio_public_secure: bool | None = None
    minio_presign_expire_seconds: int = 900
    max_upload_size_mb: int = 50
    asset_image_upload_max_size_mb: int = 8

    sse_heartbeat_seconds: int = 20
    sse_max_connection_seconds: int = 1800
    sse_event_retention_days: int = 7
    sse_compensation_page_size: int = 200
    idempotency_retention_hours: int = 24
    asset_export_max_rows: int = 10000
    checkpoint_retention_days: int = 30
    temp_file_retention_hours: int = 24
    maintenance_batch_size: int = 100

    default_episode_count: int = 20
    default_episode_duration_seconds: int = 90
    default_shot_reference_seconds: int = 15
    default_duration_strategy: str = "AI_ADAPTIVE"
    soft_delete_retention_days: int = 7

    provider_connect_timeout_seconds: int = 10
    provider_read_timeout_seconds: int = 120
    provider_request_timeout_seconds: int = 600
    provider_allow_http: bool = False
    provider_allowed_hosts: str = ""
    provider_allowed_ports: str = "443"
    provider_max_response_bytes: int = 2_000_000
    provider_max_download_bytes: int = 200_000_000
    provider_poll_interval_seconds: int = 10
    provider_unknown_reconcile_seconds: int = 30
    video_duration_tiers: str = "5,10"
    video_max_reference_media: int = 9
    ffmpeg_timeout_seconds: int = 1800
    ai_analysis_chunk_chars: int = 12000
    ai_analysis_max_chunks: int = 8
    ai_script_max_review_revisions: int = 2
    model_price_catalog_path: Path = Path("app/ai/pricing/catalog.json")

    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    media_temp_dir: Path = Path(tempfile.gettempdir()) / "moying"
    aigc_label_required: bool = True

    request_id_header: str = Field(default="X-Request-ID")
    access_token_issuer: str = "moying"
    access_token_audience: str = "moying-web"

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, value: str) -> str:
        origins = [item.strip().rstrip("/") for item in value.split(",") if item.strip()]
        if not origins:
            raise ValueError("CORS_ORIGINS 不能为空")
        return ",".join(origins)

    @field_validator("debug", mode="before")
    @classmethod
    def normalize_debug_value(cls, value):
        """兼容常见的 DEBUG=release/production 环境写法。"""
        if isinstance(value, bool):
            return value
        normalized = str(value).strip().lower()
        if normalized in {"1", "true", "yes", "on", "debug", "development"}:
            return True
        if normalized in {"0", "false", "no", "off", "release", "production"}:
            return False
        raise ValueError("DEBUG 必须使用布尔值或常见环境标识")

    @model_validator(mode="after")
    def reject_placeholder_secrets(self) -> "Settings":
        if self.app_env.lower() != "production":
            return self
        unsafe = {"replace_me", "replace_me_with_a_long_random_secret"}
        if (
            self.secret_key in unsafe
            or self.encryption_key in unsafe
            or "development-" in self.secret_key
            or "development-" in self.encryption_key
        ):
            raise ValueError("生产环境必须配置独立 SECRET_KEY 与 ENCRYPTION_KEY")
        return self

    @property
    def allowed_origins(self) -> tuple[str, ...]:
        return tuple(self.cors_origins.split(","))

    @property
    def video_duration_tier_values(self) -> tuple[Decimal, ...]:
        values = sorted(
            Decimal(item.strip()) for item in self.video_duration_tiers.split(",") if item.strip()
        )
        return tuple(value for value in values if value > 0) or (Decimal("5"),)

    @property
    def provider_allowed_host_set(self) -> frozenset[str]:
        return frozenset(
            item.strip().lower().rstrip(".")
            for item in self.provider_allowed_hosts.split(",")
            if item.strip()
        )

    @property
    def provider_allowed_port_set(self) -> frozenset[int]:
        ports: set[int] = set()
        for item in self.provider_allowed_ports.split(","):
            try:
                port = int(item.strip())
            except ValueError:
                continue
            if 0 < port <= 65535:
                ports.add(port)
        return frozenset(ports or {443})


@lru_cache
def get_settings() -> Settings:
    """缓存配置实例，避免每次依赖注入重复解析环境变量。"""
    return Settings()


settings = get_settings()

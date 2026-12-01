"""Convert all model configurations to declarative custom HTTP protocols."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010_custom_http_only"
down_revision = "0009_model_config_protocol"
branch_labels = None
depends_on = None


def _trim(value: str | None, fallback: str) -> str:
    return (value or fallback).rstrip("/")


def _default_protocol(
    provider: str,
    model_type: str,
    base_url: str | None,
) -> dict:
    default_base = {
        "openai-compatible": "https://api.openai.com/v1",
        "openai-images": "https://api.openai.com/v1",
        "openai-video": "https://api.openai.com/v1",
        "zhipu-llm": "https://open.bigmodel.cn/api/paas/v4",
        "zhipu-images": "https://open.bigmodel.cn/api/paas/v4",
        "zhipu-video": "https://open.bigmodel.cn/api/paas/v4",
    }.get(provider, "https://api.example.com/v1")
    base = _trim(base_url, default_base)
    if model_type == "LLM":
        return {
            "schema_version": "1.0",
            "endpoint_url": f"{base}/chat/completions",
            "method": "POST",
            "auth": {"type": "BEARER"},
            "headers": {},
            "request_template": {
                "model": "{{model_name}}",
                "messages": "{{messages}}",
                "temperature": 0.2,
                "response_format": {"type": "json_object"},
            },
            "response_mapping": {
                "content_path": "choices.0.message.content",
                "input_tokens_path": "usage.prompt_tokens",
                "output_tokens_path": "usage.completion_tokens",
                "request_id_path": "id",
                "model_name_path": "model",
            },
        }
    if model_type == "IMAGE":
        return {
            "schema_version": "1.0",
            "endpoint_url": f"{base}/images/generations",
            "method": "POST",
            "auth": {"type": "BEARER"},
            "headers": {},
            "request_template": {
                "model": "{{model_name}}",
                "prompt": "{{prompt}}",
                "n": 1,
                "size": "1024x1024",
            },
            "response_mapping": {
                "image_url_path": "data.0.url",
                "mime_type_path": "data.0.mime_type",
                "request_id_path": "id",
            },
        }

    is_zhipu = provider.startswith("zhipu-")
    return {
        "schema_version": "1.0",
        "endpoint_url": f"{base}/{'videos/generations' if is_zhipu else 'videos'}",
        "method": "POST",
        "auth": {"type": "BEARER"},
        "headers": {},
        "request_template": {
            "model": "{{model_name}}",
            "prompt": "{{prompt}}",
            "duration": "{{duration_sec}}",
            "aspect_ratio": "{{aspect_ratio}}",
            "reference_media": "{{reference_media}}",
            **(
                {"size": "1080x1920", "fps": 30, "with_audio": False}
                if is_zhipu
                else {}
            ),
        },
        "response_mapping": {"error_message_path": "error.message"},
        "video": {
            "query_url": f"{base}/"
            f"{'async-result/{{task_id}}' if is_zhipu else 'videos/{{task_id}}'}",
            "query_method": "GET",
            "task_id_path": "id",
            "status_path": "task_status" if is_zhipu else "status",
            "result_url_path": (
                "video_result.0.url" if is_zhipu else "output.url"
            ),
            "status_mapping": {
                "queued": "QUEUED",
                "pending": "QUEUED",
                "submitted": "SUBMITTED",
                "processing": "RUNNING",
                "in_progress": "RUNNING",
                "running": "RUNNING",
                "completed": "SUCCEEDED",
                "succeeded": "SUCCEEDED",
                "success": "SUCCEEDED",
                "failed": "FAILED",
                "error": "FAILED",
                "cancelled": "CANCELLED",
                "canceled": "CANCELLED",
            },
            "supported_durations": [5, 10],
            "download_with_auth": False,
        },
    }


def upgrade() -> None:
    bind = op.get_bind()
    table = sa.Table("model_configs", sa.MetaData(), autoload_with=bind)
    rows = bind.execute(
        sa.select(
            table.c.id,
            table.c.provider,
            table.c.model_type,
            table.c.base_url,
            table.c.protocol_config,
        )
    ).mappings()
    for row in rows:
        if (
            row["provider"] == "custom-http"
            and isinstance(row["protocol_config"], dict)
            and row["protocol_config"]
        ):
            continue
        protocol = _default_protocol(
            str(row["provider"]),
            str(row["model_type"]),
            row["base_url"],
        )
        bind.execute(
            sa.update(table)
            .where(table.c.id == row["id"])
            .values(
                provider="custom-http",
                base_url=None,
                protocol_config=protocol,
                enabled=False,
                is_default=False,
                last_test_status=None,
                last_test_latency_ms=None,
                last_test_error_code=None,
                last_tested_at=None,
            )
        )


def downgrade() -> None:
    """The adapter-to-protocol conversion is intentionally irreversible."""

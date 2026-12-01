"""Backfill structured-output defaults for migrated MiMo LLM protocols."""

from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op

revision = "0011_llm_protocol_defaults"
down_revision = "0010_custom_http_only"
branch_labels = None
depends_on = None


def _protocol_dict(value) -> dict | None:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _is_mimo_protocol(model_name: str, protocol: dict) -> bool:
    endpoint = str(protocol.get("endpoint_url") or "").lower()
    return model_name.lower() == "mimo-v2.6-flash" or "xiaomimimo.com" in endpoint


def _upgrade_protocol(protocol: dict) -> bool:
    request_template = protocol.setdefault("request_template", {})
    response_mapping = protocol.setdefault("response_mapping", {})
    changed = False
    if (
        isinstance(request_template, dict)
        and "max_completion_tokens" not in request_template
        and "max_tokens" not in request_template
    ):
        request_template["max_completion_tokens"] = 8192
        changed = True
    if isinstance(response_mapping, dict) and not response_mapping.get("finish_reason_path"):
        response_mapping["finish_reason_path"] = "choices.0.finish_reason"
        changed = True
    return changed


def _downgrade_protocol(protocol: dict) -> bool:
    request_template = protocol.get("request_template")
    response_mapping = protocol.get("response_mapping")
    changed = False
    if isinstance(request_template, dict) and request_template.get("max_completion_tokens") == 8192:
        request_template.pop("max_completion_tokens", None)
        changed = True
    if (
        isinstance(response_mapping, dict)
        and response_mapping.get("finish_reason_path") == "choices.0.finish_reason"
    ):
        response_mapping.pop("finish_reason_path", None)
        changed = True
    return changed


def _update_protocols(*, downgrade: bool) -> None:
    connection = op.get_bind()
    model_configs = sa.table(
        "model_configs",
        sa.column("id", sa.Uuid()),
        sa.column("model_name", sa.String()),
        sa.column("model_type", sa.String()),
        sa.column("protocol_config", sa.JSON()),
        sa.column("deleted_at", sa.DateTime(timezone=True)),
    )
    rows = connection.execute(
        sa.select(
            model_configs.c.id,
            model_configs.c.model_name,
            model_configs.c.protocol_config,
        ).where(
            model_configs.c.model_type == "LLM",
            model_configs.c.deleted_at.is_(None),
        )
    ).mappings()
    for row in rows:
        protocol = _protocol_dict(row["protocol_config"])
        if protocol is None or not _is_mimo_protocol(row["model_name"], protocol):
            continue
        changed = _downgrade_protocol(protocol) if downgrade else _upgrade_protocol(protocol)
        if changed:
            connection.execute(
                model_configs.update()
                .where(model_configs.c.id == row["id"])
                .values(protocol_config=protocol)
            )


def upgrade() -> None:
    _update_protocols(downgrade=False)


def downgrade() -> None:
    _update_protocols(downgrade=True)

"""MiMo custom protocol backfill for structured JSON output."""

from __future__ import annotations

import importlib

migration = importlib.import_module("app.db.migrations.versions.0011_llm_protocol_defaults")


def test_mimo_protocol_gets_output_budget_and_finish_reason_path() -> None:
    protocol = {
        "endpoint_url": "https://token-plan-cn.xiaomimimo.com/v1/chat/completions",
        "request_template": {"messages": "{{messages}}"},
        "response_mapping": {"content_path": "choices.0.message.content"},
    }

    assert migration._is_mimo_protocol("mimo-v2.6-flash", protocol)
    assert migration._upgrade_protocol(protocol) is True
    assert protocol["request_template"]["max_completion_tokens"] == 8192
    assert protocol["response_mapping"]["finish_reason_path"] == "choices.0.finish_reason"


def test_existing_output_budget_is_not_overwritten() -> None:
    protocol = {
        "endpoint_url": "https://token-plan-cn.xiaomimimo.com/v1/chat/completions",
        "request_template": {"max_tokens": 4096},
        "response_mapping": {"content_path": "choices.0.message.content"},
    }

    migration._upgrade_protocol(protocol)
    assert "max_completion_tokens" not in protocol["request_template"]
    assert protocol["request_template"]["max_tokens"] == 4096

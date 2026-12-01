"""Legacy provider migration templates for the custom-http-only rollout."""

from __future__ import annotations

import importlib

migration = importlib.import_module(
    "app.db.migrations.versions.0010_custom_http_only"
)


def test_legacy_llm_template_uses_full_endpoint() -> None:
    protocol = migration._default_protocol(
        "zhipu-llm",
        "LLM",
        "https://open.bigmodel.cn/api/paas/v4/",
    )
    assert protocol["endpoint_url"].endswith("/chat/completions")
    assert protocol["response_mapping"]["content_path"] == "choices.0.message.content"


def test_legacy_image_template_uses_url_mapping() -> None:
    protocol = migration._default_protocol(
        "openai-images",
        "IMAGE",
        "https://api.openai.com/v1",
    )
    assert protocol["endpoint_url"].endswith("/images/generations")
    assert protocol["response_mapping"]["image_url_path"] == "data.0.url"


def test_legacy_video_template_uses_provider_specific_query() -> None:
    zhipu = migration._default_protocol(
        "zhipu-video",
        "VIDEO",
        "https://open.bigmodel.cn/api/paas/v4",
    )
    assert zhipu["video"]["query_url"].endswith("/async-result/{{task_id}}")
    assert zhipu["video"]["status_path"] == "task_status"

    openai = migration._default_protocol(
        "openai-video",
        "VIDEO",
        "https://api.openai.com/v1",
    )
    assert openai["video"]["query_url"].endswith("/videos/{{task_id}}")
    assert openai["video"]["status_path"] == "status"

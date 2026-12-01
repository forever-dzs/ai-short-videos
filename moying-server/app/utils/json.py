"""可复用的 JSON 与哈希工具。"""

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    """生成稳定 JSON，用于请求哈希和内容哈希。"""
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_json(value: Any) -> str:
    return sha256_text(canonical_json(value))


def sanitize_summary(payload: dict[str, Any]) -> dict[str, Any]:
    """对 Job input_payload 做白名单化摘要，避免泄露原文与凭证。"""
    allowed = {
        "project_id",
        "novel_id",
        "episode_id",
        "script_id",
        "shot_id",
        "shot_ids",
        "asset_id",
        "asset_version_id",
        "asset_type",
        "source_script_version",
        "source_script_hash",
        "source_version",
        "episode_count",
        "target_duration_sec",
        "target_episode_duration_sec",
        "aspect_ratio",
        "model_type",
        "provider",
        "model_name",
        "generation_strategy",
        "review_revision_limit",
    }
    summary: dict[str, Any] = {}
    for key in allowed:
        if key in payload:
            value = payload[key]
            if isinstance(value, str) and len(value) > 200:
                value = f"{value[:197]}..."
            summary[key] = value
    return summary


def sanitize_output_summary(payload: dict[str, Any]) -> dict[str, Any]:
    """只公开任务结果的稳定标识和计数，未知字段一律丢弃。"""
    allowed = {
        "ok",
        "batch_id",
        "job_id",
        "asset_id",
        "asset_version_id",
        "episode_id",
        "episode_video_id",
        "media_object_id",
        "segment_count",
        "segment_ids",
        "duration_sec",
    }
    return {key: payload[key] for key in allowed if key in payload}

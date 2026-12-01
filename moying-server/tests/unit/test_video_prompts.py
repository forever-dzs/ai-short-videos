"""Video prompt composition keeps shot context and asset mappings."""

from __future__ import annotations

from app.core.config import get_settings
from app.media.segment_planner import SegmentPlanner
from app.media.video_prompts import compose_video_prompt


def test_compose_video_prompt_keeps_all_visual_context() -> None:
    prompt = compose_video_prompt(
        prompt_override="\u4f7f\u7528\u51b7\u6696\u5bf9\u6bd4\u8272\u8c03",
        video_prompt="\u4eba\u7269\u8d70\u5165\u96e8\u591c",
        scene_description="\u65e7\u8f66\u7ad9\u7684\u7a97\u5916\u4e0b\u7740\u5be8\u96e8",
        dialogue="\u522b\u56de\u5934",
        camera_movement="\u7f13\u6162\u63a8\u8fdb",
        shot_size="\u4e2d\u666f",
        reference_assets=[
            {
                "asset_version_id": "asset-version-1",
                "asset_name": "\u6797\u6f88",
                "asset_type": "CHARACTER",
                "asset_description": "\u9ed1\u8272\u5927\u8863\uff0c\u5de6\u7709\u6709\u75a4",
            }
        ],
    )

    assert "\u4eba\u7269\u8d70\u5165\u96e8\u591c" in prompt
    assert "\u65e7\u8f66\u7ad9\u7684\u7a97\u5916\u4e0b\u7740\u5be8\u96e8" in prompt
    assert "\u7f13\u6162\u63a8\u8fdb" in prompt
    assert "\u4e2d\u666f" in prompt
    assert "### \u955c\u5934\u63d0\u793a" in prompt
    assert "### \u955c\u5934\u5185\u5bb9" in prompt
    assert "### \u955c\u5934\u8bed\u8a00" in prompt
    assert "### \u8868\u6f14\u4e0e\u53f0\u8bcd" in prompt
    assert "### \u53c2\u8003\u56fe" in prompt
    assert "### \u8d44\u4ea7\u8bbe\u5b9a" in prompt
    assert "\u53c2\u8003\u56fe 1\uff1a\u89d2\u8272\u300c\u6797\u6f88\u300d" in prompt
    assert "\u4fdd\u6301\u53c2\u8003\u56fe\u4e2d\u7684\u89d2\u8272\u4e94\u5b98" in prompt


def test_segment_planner_carries_reference_assets() -> None:
    reference_assets = [
        {
            "asset_version_id": "00000000-0000-0000-0000-000000000003",
            "asset_name": "\u6797\u6f88",
            "asset_type": "CHARACTER",
            "asset_description": "\u9ed1\u8272\u5927\u8863",
        }
    ]
    plan = SegmentPlanner(get_settings()).plan(
        [
            {
                "shot_id": "00000000-0000-0000-0000-000000000001",
                "shot_version_id": "00000000-0000-0000-0000-000000000002",
                "duration_sec": 5,
                "scene_description": "\u96e8\u591c\u8f66\u7ad9",
                "video_prompt": "\u4eba\u7269\u8d70\u5411\u955c\u5934",
                "reference_assets": reference_assets,
            }
        ],
        aspect_ratio="9:16",
    )[0]

    assert plan.reference_assets == reference_assets
    assert "\u53c2\u8003\u56fe 1\uff1a\u89d2\u8272\u300c\u6797\u6f88\u300d" in plan.prompt


def test_segment_planner_uses_custom_prompt_verbatim() -> None:
    custom_prompt = "\u7528\u6237\u81ea\u5b9a\u4e49\u7684\u5b8c\u6574\u89c6\u9891\u63d0\u793a\u8bcd"
    plan = SegmentPlanner(get_settings()).plan(
        [
            {
                "shot_id": "00000000-0000-0000-0000-000000000001",
                "shot_version_id": "00000000-0000-0000-0000-000000000002",
                "duration_sec": 5,
                "scene_description": "\u4e0d\u5e94\u88ab\u8ffd\u52a0\u7684\u955c\u5934\u63cf\u8ff0",
                "video_prompt": (
                    "\u4e0d\u5e94\u88ab\u4f7f\u7528\u7684\u9ed8\u8ba4\u63d0\u793a\u8bcd"
                ),
                "video_prompt_override": custom_prompt,
                "reference_assets": [],
            }
        ],
        aspect_ratio="9:16",
    )[0]

    assert plan.prompt == custom_prompt

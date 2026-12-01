"""Video segment planning honors user duration strategy."""

from __future__ import annotations

from decimal import Decimal

from app.core.config import get_settings
from app.media.segment_planner import SegmentPlanner

SHOT = {
    "shot_id": "00000000-0000-0000-0000-000000000001",
    "shot_version_id": "00000000-0000-0000-0000-000000000002",
    "duration_sec": 15,
    "video_prompt": "人物走入雪夜",
}


def test_video_segment_strategy_changes_model_call_count() -> None:
    planner = SegmentPlanner(get_settings())

    auto = planner.plan([SHOT], aspect_ratio="9:16", segment_strategy="AUTO")
    prefer_10 = planner.plan(
        [SHOT],
        aspect_ratio="9:16",
        segment_strategy="PREFER_10S",
    )
    prefer_5 = planner.plan(
        [SHOT],
        aspect_ratio="9:16",
        segment_strategy="PREFER_5S",
    )

    assert len(auto) == 2
    assert len(prefer_10) == 2
    assert len(prefer_5) == 3


def test_single_shot_plan_keeps_exact_duration_without_splitting() -> None:
    plan = SegmentPlanner(get_settings()).plan(
        [{**SHOT, "duration_sec": 14}],
        aspect_ratio="9:16",
        split_by_duration=False,
    )

    assert len(plan) == 1
    assert plan[0].duration_sec == 14


def test_single_shot_split_uses_model_supported_durations() -> None:
    plan = SegmentPlanner(get_settings()).plan(
        [{**SHOT, "duration_sec": 14}],
        aspect_ratio="9:16",
        duration_tiers=(Decimal("5"),),
    )

    assert len(plan) == 3
    assert all(item.duration_sec == 5 for item in plan)

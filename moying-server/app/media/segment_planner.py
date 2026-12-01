"""ShotVersion 到 VideoSegment 的确定性规划器。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.core.config import Settings
from app.media.video_prompts import compose_video_prompt


@dataclass(frozen=True)
class PlannedSegment:
    segment_no: int
    shot_id: str
    shot_version_id: str
    duration_sec: Decimal
    aspect_ratio: str
    prompt: str
    asset_version_ids: list[str]
    reference_assets: list[dict[str, Any]]


class SegmentPlanner:
    """按固定能力档位切分，重试时直接复用 Batch 内规划结果。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def plan(
        self,
        shots: list[dict],
        *,
        aspect_ratio: str,
        prompt_override: str | None = None,
        segment_strategy: str = "AUTO",
        split_by_duration: bool = True,
        duration_tiers: tuple[Decimal, ...] | None = None,
    ) -> list[PlannedSegment]:
        configured_tiers = duration_tiers or self.settings.video_duration_tier_values
        if duration_tiers is not None:
            tiers = configured_tiers
        elif segment_strategy == "PREFER_5S":
            tiers = tuple(item for item in configured_tiers if item == 5) or (configured_tiers[0],)
        elif segment_strategy == "PREFER_10S":
            tiers = tuple(item for item in configured_tiers if item == 10) or (
                configured_tiers[-1],
            )
        else:
            tiers = configured_tiers
        largest = tiers[-1]
        plans: list[PlannedSegment] = []
        segment_no = 1
        for shot in shots:
            remaining = Decimal(str(shot["duration_sec"]))
            reference_assets = shot.get("reference_assets", [])
            custom_prompt = shot.get("video_prompt_override")
            prompt = compose_video_prompt(
                prompt_override=prompt_override,
                custom_prompt=custom_prompt,
                video_prompt=shot.get("video_prompt"),
                scene_description=shot.get("scene_description"),
                dialogue=shot.get("dialogue"),
                camera_movement=shot.get("camera_movement"),
                shot_size=shot.get("shot_size"),
                reference_assets=reference_assets,
            )
            if not split_by_duration:
                plans.append(
                    PlannedSegment(
                        segment_no=segment_no,
                        shot_id=str(shot["shot_id"]),
                        shot_version_id=str(shot["shot_version_id"]),
                        duration_sec=remaining,
                        aspect_ratio=aspect_ratio,
                        prompt=prompt,
                        asset_version_ids=shot.get("asset_version_ids", []),
                        reference_assets=reference_assets,
                    )
                )
                segment_no += 1
                continue
            while remaining > 0:
                duration = min(remaining, largest)
                if duration not in tiers:
                    duration = next(
                        (tier for tier in reversed(tiers) if tier <= duration),
                        tiers[0],
                    )
                remaining -= duration
                plans.append(
                    PlannedSegment(
                        segment_no=segment_no,
                        shot_id=str(shot["shot_id"]),
                        shot_version_id=str(shot["shot_version_id"]),
                        duration_sec=duration,
                        aspect_ratio=aspect_ratio,
                        prompt=prompt,
                        asset_version_ids=shot.get("asset_version_ids", []),
                        reference_assets=reference_assets,
                    )
                )
                segment_no += 1
        return plans

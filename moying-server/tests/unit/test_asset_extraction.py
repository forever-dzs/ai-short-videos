"""资产抽取输出与图片 Prompt 拼装。"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.ai.schemas.storyboard import AssetExtractionOutput, ExtractedAsset
from app.modules.images.prompt_composer import (
    asset_image_layout,
    compose_asset_image_prompt,
)


def _asset(**overrides) -> dict:
    payload = {
        "asset_type": "CHARACTER",
        "name": "沈砚",
        "description": "清瘦冷峻的青年剑客。",
        "prompt": "二十八岁男性，窄长脸，墨黑长发半束，深青交领长袍。",
        "relation_type": "CHARACTER",
        "shot_nos": [1, 3],
    }
    payload.update(overrides)
    return payload


def test_asset_extraction_requires_unique_sorted_shot_numbers() -> None:
    parsed = AssetExtractionOutput(assets=[_asset()])
    assert parsed.assets[0].shot_nos == [1, 3]

    with pytest.raises(ValidationError):
        ExtractedAsset(**_asset(shot_nos=[3, 1]))
    with pytest.raises(ValidationError):
        ExtractedAsset(**_asset(shot_nos=[1, 1]))


def test_asset_extraction_rejects_duplicate_assets() -> None:
    with pytest.raises(ValidationError):
        AssetExtractionOutput(assets=[_asset(), _asset(shot_nos=[2])])


def test_character_prompt_adds_sheet_layout() -> None:
    prompt = compose_asset_image_prompt(
        asset_type="CHARACTER",
        asset_name="沈砚",
        base_prompt="深青交领长袍，左眼下方浅疤。",
    )

    assert asset_image_layout("CHARACTER") == "CHARACTER_SHEET"
    assert "上半部分为三视图" in prompt
    assert "下半部分为十二表情图" in prompt
    assert "深青交领长袍，左眼下方浅疤。" in prompt


@pytest.mark.parametrize("asset_type", ["SCENE", "PROP"])
def test_non_character_prompt_adds_three_view_layout(asset_type: str) -> None:
    prompt = compose_asset_image_prompt(
        asset_type=asset_type,
        asset_name="青玉佩",
        base_prompt="青玉材质，环形结构，边缘有浅裂纹。",
    )

    assert asset_image_layout(asset_type) == "THREE_VIEW"
    assert "三视图设定图" in prompt
    assert "十二表情图" not in prompt


def test_single_view_profile_removes_sheet_layout() -> None:
    prompt = compose_asset_image_prompt(
        asset_type="CHARACTER",
        asset_name="沈砚",
        base_prompt="深青交领长袍，左眼下方浅疤。",
        profile="SINGLE_VIEW",
    )

    assert asset_image_layout("CHARACTER", "SINGLE_VIEW") == "SINGLE_VIEW"
    assert "正面设定图" in prompt
    assert "十二表情图" not in prompt
    assert "三视图" not in prompt

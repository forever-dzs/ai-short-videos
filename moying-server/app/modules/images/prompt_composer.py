"""资产图片提示词的确定性版式拼装。"""

from __future__ import annotations

COMMON_RULES = "\n".join(
    [
        "画面干净清晰，使用统一的正交视图或设定图风格。",
        "每个区域之间有明确间隔，不重叠、不裁切。",
        "不添加文字、水印、标志、边框或额外装饰。",
    ]
)


def asset_image_layout(asset_type: str, profile: str = "STANDARD") -> str:
    if profile == "SINGLE_VIEW":
        return "SINGLE_VIEW"
    if profile == "THREE_VIEW":
        return "THREE_VIEW"
    return "CHARACTER_SHEET" if asset_type == "CHARACTER" else "THREE_VIEW"


def compose_asset_image_prompt(
    *,
    asset_type: str,
    asset_name: str,
    base_prompt: str,
    profile: str = "STANDARD",
) -> str:
    visual_prompt = base_prompt.strip()
    layout = asset_image_layout(asset_type, profile)
    if layout == "SINGLE_VIEW":
        view_type = "角色" if asset_type == "CHARACTER" else (
            "场景" if asset_type == "SCENE" else "道具"
        )
        return "\n".join(
            [
                f"{view_type}「{asset_name}」的正面设定图。",
                visual_prompt,
                "画布为 1:1，主体完整居中，使用统一的正交视图和设定图风格。",
                "只展示同一个对象，保持结构、材质、颜色和比例一致。",
                COMMON_RULES,
            ]
        )

    if layout == "CHARACTER_SHEET":
        return "\n".join(
            [
                f"角色「{asset_name}」的角色设定图。",
                visual_prompt,
                "画布为 1:1，整体分为上下两部分。",
                "上半部分为三视图，从左到右依次是正面全身、侧面全身、背面全身。",
                (
                    "下半部分为十二表情图，按 4 列 3 行排列，表情依次为："
                    "平静、微笑、大笑、悲伤、哭泣、愤怒、惊讶、恐惧、厌恶、沉思、疲惫、坚定。"
                ),
                (
                    "三个全身视图必须是同一个角色，保持相同脸型、发型、服装、配色和比例；"
                    "十二个表情也必须保持同一人物设定。"
                ),
                COMMON_RULES,
            ]
        )

    view_type = "场景" if asset_type == "SCENE" else "道具"
    return "\n".join(
        [
            f"{view_type}「{asset_name}」的三视图设定图。",
            visual_prompt,
            "画布为 1:1，从左到右依次为三个等宽区域，分别展示正面视角、侧面视角、背面视角。",
            "三个区域必须表现同一个对象，保持结构、材质、颜色和比例一致。",
            COMMON_RULES,
        ]
    )

"""Compose the text and visual mappings sent to video providers."""

from __future__ import annotations

from typing import Any

ASSET_TYPE_LABELS = {
    "CHARACTER": "角色",
    "SCENE": "场景",
    "PROP": "道具",
}


def _text(value: Any) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def _clip(value: str, limit: int) -> str:
    return value if len(value) <= limit else f"{value[:limit].rstrip()}..."


def _section(title: str, content: str) -> str:
    return f"### {title}\n\n{content.strip()}"


def compose_video_prompt(
    *,
    prompt_override: str | None = None,
    custom_prompt: str | None = None,
    video_prompt: str | None = None,
    scene_description: str | None = None,
    dialogue: str | None = None,
    camera_movement: str | None = None,
    shot_size: str | None = None,
    reference_assets: list[dict[str, Any]] | None = None,
) -> str:
    """Keep user intent while adding shot context and image-to-asset mappings."""
    sections: list[str] = []
    override = _text(prompt_override)
    custom = _text(custom_prompt)
    main_prompt = _text(video_prompt)
    scene = _text(scene_description)

    if custom:
        sections.append(_clip(custom, 8000))
    elif override:
        sections.append(_section("整集要求", _clip(override, 2000)))
    if not custom and main_prompt:
        sections.append(_section("镜头提示", _clip(main_prompt, 2000)))
    if not custom and scene and scene != main_prompt:
        sections.append(_section("镜头内容", _clip(scene, 1200)))
    if not custom and not main_prompt and not scene:
        sections.append(_section("镜头提示", "根据参考资产生成连续、自然的镜头画面"))

    camera_text = "，".join(
        item
        for item in (
            _text(shot_size),
            _text(camera_movement),
        )
        if item
    )
    if not custom and camera_text:
        sections.append(_section("镜头语言", camera_text))

    dialogue_text = _text(dialogue)
    if not custom and dialogue_text:
        sections.append(_section("表演与台词", _clip(dialogue_text, 400)))

    references = [
        item
        for item in reference_assets or []
        if isinstance(item, dict) and item.get("asset_name")
    ]
    if references:
        mappings = []
        definitions = []
        for index, item in enumerate(references, start=1):
            asset_type = ASSET_TYPE_LABELS.get(
                str(item.get("asset_type") or ""),
                "资产",
            )
            asset_name = _text(item.get("asset_name"))
            mappings.append(f"- 参考图 {index}：{asset_type}「{asset_name}」")
            description = _text(item.get("asset_description") or item.get("asset_prompt"))
            if description:
                definitions.append(
                    f"- {asset_type}「{asset_name}」：{_clip(description, 160)}"
                )
        sections.append(_section("参考图", "\n".join(mappings)))
        if definitions:
            sections.append(_section("资产设定", "\n".join(definitions)))
        sections.append(
            "保持参考图中的角色五官、发型、服装和场景结构一致，不要替换人物或环境。"
        )

    return "\n\n".join(sections)

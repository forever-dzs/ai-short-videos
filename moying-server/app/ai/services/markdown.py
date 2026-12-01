"""Markdown 剧本结构化解析与确定性 Hash。"""

from __future__ import annotations

import re

from app.ai.schemas.script import ScriptDocument, ScriptSection
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.utils.json import canonical_json, sha256_text

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_DIALOGUE = re.compile(r"^\s*[^：:\n]{1,20}[：:]\s*(.+)$")
_EPISODE_HEADING = re.compile(
    r"^\s{0,3}#{1,6}\s*第\s*([零一二三四五六七八九十百0-9]+)\s*集"
)
_CHINESE_DIGITS = {
    "零": 0,
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def parse_script_markdown(markdown: str) -> ScriptDocument:
    normalized = markdown.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        raise AppError(422, ErrorCode.VALIDATION_ERROR, "剧本 Markdown 不能为空")
    lines = normalized.splitlines()
    title = ""
    sections: list[ScriptSection] = []
    current_heading = ""
    current_level = 1
    current_lines: list[str] = []
    dialogue_lines: list[str] = []
    characters: set[str] = set()
    for line in lines:
        heading = _HEADING.match(line)
        if heading:
            if current_heading:
                sections.append(
                    ScriptSection(
                        level=current_level,
                        heading=current_heading,
                        content="\n".join(current_lines).strip(),
                    )
                )
            current_level = len(heading.group(1))
            current_heading = heading.group(2).strip()
            current_lines = []
            if current_level == 1 and not title:
                title = current_heading
            continue
        current_lines.append(line)
        dialogue = _DIALOGUE.match(line)
        if dialogue and "：" in line:
            character = line.split("：", 1)[0].strip()
            if character:
                characters.add(character)
            dialogue_lines.append(dialogue.group(1).strip())
        elif dialogue and ":" in line:
            character = line.split(":", 1)[0].strip()
            if character:
                characters.add(character)
            dialogue_lines.append(dialogue.group(1).strip())
    if current_heading:
        sections.append(
            ScriptSection(
                level=current_level,
                heading=current_heading,
                content="\n".join(current_lines).strip(),
            )
        )
    if not title:
        title = "未命名剧本"
    word_count = len(re.sub(r"\s+", "", normalized))
    return ScriptDocument(
        title=title,
        sections=sections,
        character_names=sorted(characters),
        dialogue_lines=dialogue_lines,
        word_count=word_count,
    )


def script_content_hash(markdown: str, content_json: dict) -> str:
    return sha256_text(canonical_json({"markdown": markdown, "json": content_json}))


def script_episode_numbers(markdown: str) -> list[int]:
    numbers: list[int] = []
    for line in markdown.replace("\r\n", "\n").replace("\r", "\n").splitlines():
        match = _EPISODE_HEADING.match(line)
        if match:
            numbers.append(_parse_episode_number(match.group(1)))
    return numbers


def validate_script_episode_count(markdown: str, expected: int) -> tuple[bool, list[int]]:
    numbers = script_episode_numbers(markdown)
    return numbers == list(range(1, expected + 1)), numbers


def _parse_episode_number(value: str) -> int:
    if value.isdigit():
        return int(value)
    if value == "十":
        return 10
    if "百" in value:
        return 100
    if "十" in value:
        left, right = value.split("十", 1)
        tens = _CHINESE_DIGITS.get(left, 1) if left else 1
        ones = _CHINESE_DIGITS.get(right, 0) if right else 0
        return tens * 10 + ones
    return _CHINESE_DIGITS.get(value, 0)

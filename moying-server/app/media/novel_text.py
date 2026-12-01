"""TXT、Markdown、DOCX 小说文本提取与章节切分。"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass

from docx import Document

from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.utils.file_validation import detect_prompt_injection, sha256_bytes

_CHAPTER_HEADING = re.compile(
    r"^\s*(?:#{1,4}\s*)?(第[零一二三四五六七八九十百千万0-9]+[章节卷回部].*|"
    r"Chapter\s+\d+.*|序章.*|楔子.*|尾声.*)\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedChapter:
    seq: int
    title: str
    content: str
    content_hash: str
    word_count: int


def extract_text(data: bytes, suffix: str) -> str:
    if suffix == ".docx":
        try:
            document = Document(io.BytesIO(data))
        except Exception as exc:
            raise AppError(
                422,
                ErrorCode.FILE_VALIDATION_FAILED,
                "DOCX 文档无法解析",
            ) from exc
        return "\n".join(paragraph.text for paragraph in document.paragraphs).strip()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return data.decode("gb18030")
        except UnicodeDecodeError as exc:
            raise AppError(
                422,
                ErrorCode.FILE_VALIDATION_FAILED,
                "文本编码无法识别",
            ) from exc


def normalize_novel_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    normalized = re.sub(r"[ \t]+\n", "\n", normalized)
    normalized = re.sub(r"\n{4,}", "\n\n\n", normalized)
    return normalized.strip()


def split_chapters(text: str) -> list[ParsedChapter]:
    normalized = normalize_novel_text(text)
    if not normalized:
        raise AppError(422, ErrorCode.FILE_VALIDATION_FAILED, "小说文本为空")
    lines = normalized.splitlines()
    starts: list[tuple[int, str]] = []
    for index, line in enumerate(lines):
        match = _CHAPTER_HEADING.match(line)
        if match:
            starts.append((index, match.group(1).strip()))
    if not starts:
        starts = [(0, "全文")]
    chapters: list[ParsedChapter] = []
    for position, (start, title) in enumerate(starts, start=1):
        end = starts[position][0] if position < len(starts) else len(lines)
        content_lines = lines[start + (0 if title == "全文" else 1) : end]
        content = "\n".join(content_lines).strip()
        if not content:
            content = title
        encoded = content.encode("utf-8")
        chapters.append(
            ParsedChapter(
                seq=len(chapters) + 1,
                title=title[:255],
                content=content,
                content_hash=sha256_bytes(encoded),
                word_count=len(re.sub(r"\s+", "", content)),
            )
        )
    return chapters


def novel_safety_metadata(text: str) -> dict:
    matches = detect_prompt_injection(text)
    return {
        "prompt_injection_detected": bool(matches),
        "prompt_injection_indicators": matches,
        "untrusted_input": True,
    }

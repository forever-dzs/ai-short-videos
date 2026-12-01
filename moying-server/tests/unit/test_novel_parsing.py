"""小说文件校验与章节切分。"""

from __future__ import annotations

import io

from docx import Document

from app.media.novel_text import extract_text, split_chapters
from app.utils.file_validation import validate_declared_file, validate_file_bytes


def test_txt_chapter_split_and_declared_file_validation() -> None:
    content = "第一章 雪落\n长安大雪。\n\n第二章 城南\n故人归来。".encode()
    safe_name, suffix = validate_declared_file(
        filename="雪落.txt",
        content_type="text/plain",
        size_bytes=len(content),
        max_size_bytes=50 * 1024 * 1024,
    )
    validate_file_bytes(content, suffix)
    chapters = split_chapters(extract_text(content, suffix))
    assert safe_name == "雪落.txt"
    assert [chapter.title for chapter in chapters] == ["第一章 雪落", "第二章 城南"]
    assert all(chapter.word_count > 0 for chapter in chapters)


def test_docx_extraction_and_zip_validation() -> None:
    document = Document()
    document.add_heading("第一章 雪落", level=1)
    document.add_paragraph("长安城下起大雪。")
    document.add_heading("第二章 城南", level=1)
    document.add_paragraph("故人再次归来。")
    buffer = io.BytesIO()
    document.save(buffer)
    data = buffer.getvalue()
    validate_file_bytes(data, ".docx")
    chapters = split_chapters(extract_text(data, ".docx"))
    assert len(chapters) == 2
    assert chapters[0].title == "第一章 雪落"

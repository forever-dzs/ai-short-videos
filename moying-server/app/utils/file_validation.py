"""小说文件扩展名、MIME、文件头与文本安全检查。"""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from pathlib import Path

from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError

_ALLOWED_FORMATS = {
    ".txt": {"text/plain", "application/octet-stream", ""},
    ".md": {"text/markdown", "text/plain", "application/octet-stream", ""},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/octet-stream",
        "",
    },
}
_ALLOWED_IMAGE_FORMATS = {
    ".jpg": {"image/jpeg", "application/octet-stream", ""},
    ".jpeg": {"image/jpeg", "application/octet-stream", ""},
    ".png": {"image/png", "application/octet-stream", ""},
    ".webp": {"image/webp", "application/octet-stream", ""},
}
_CANONICAL_IMAGE_CONTENT_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
_PATH_UNSAFE = re.compile(r"[\\/\x00-\x1f]")
_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"system\s+prompt", re.IGNORECASE),
    re.compile(r"忽略(之前|以上|所有).{0,12}(指令|提示词)"),
    re.compile(r"执行.{0,12}(命令|工具)"),
)


def normalize_filename(filename: str) -> tuple[str, str]:
    """规范化文件名并返回安全文件名与小写扩展名。"""
    candidate = filename.strip()
    if "/" in candidate or "\\" in candidate or _PATH_UNSAFE.search(candidate):
        raise AppError(422, ErrorCode.FILE_VALIDATION_FAILED, "文件名无效")
    raw = Path(candidate).name
    if not raw:
        raise AppError(422, ErrorCode.FILE_VALIDATION_FAILED, "文件名无效")
    suffix = Path(raw).suffix.lower()
    if suffix not in _ALLOWED_FORMATS:
        raise AppError(
            422,
            ErrorCode.FILE_VALIDATION_FAILED,
            "仅支持 TXT、MD、DOCX 文件",
        )
    stem = Path(raw).stem.strip() or "novel"
    return f"{stem[:200]}{suffix}", suffix


def validate_declared_file(
    *,
    filename: str,
    content_type: str,
    size_bytes: int,
    max_size_bytes: int,
) -> tuple[str, str]:
    safe_name, suffix = normalize_filename(filename)
    if size_bytes <= 0 or size_bytes > max_size_bytes:
        raise AppError(
            413,
            ErrorCode.FILE_VALIDATION_FAILED,
            f"文件大小必须在 1～{max_size_bytes // (1024 * 1024)}MB 之间",
        )
    normalized_type = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized_type not in _ALLOWED_FORMATS[suffix]:
        raise AppError(
            422,
            ErrorCode.FILE_VALIDATION_FAILED,
            "文件 MIME 与扩展名不匹配",
            details={"extension": suffix, "content_type": content_type},
        )
    return safe_name, suffix


def validate_file_bytes(data: bytes, suffix: str) -> bytes:
    """校验文件头并返回可解析原始内容；docx 必须是有效 ZIP 容器。"""
    if not data:
        raise AppError(422, ErrorCode.MEDIA_UPLOAD_INCOMPLETE, "上传文件为空")
    if suffix == ".docx":
        if not data.startswith(b"PK"):
            raise AppError(
                422,
                ErrorCode.FILE_VALIDATION_FAILED,
                "DOCX 文件头无效",
            )
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if "word/document.xml" not in archive.namelist():
                    raise ValueError("missing word/document.xml")
        except (zipfile.BadZipFile, ValueError) as exc:
            raise AppError(
                422,
                ErrorCode.FILE_VALIDATION_FAILED,
                "DOCX 文件结构无效",
            ) from exc
        return data
    if b"\x00" in data[:8192]:
        raise AppError(422, ErrorCode.FILE_VALIDATION_FAILED, "文本文件包含二进制内容")
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            data.decode("gb18030")
        except UnicodeDecodeError as gb_exc:
            raise AppError(
                422,
                ErrorCode.FILE_VALIDATION_FAILED,
                "文本编码无法识别",
            ) from gb_exc
    return data


def normalize_image_filename(filename: str) -> tuple[str, str]:
    """规范化资产图片文件名，并返回安全文件名与小写扩展名。"""
    candidate = filename.strip()
    if "/" in candidate or "\\" in candidate or _PATH_UNSAFE.search(candidate):
        raise AppError(422, ErrorCode.FILE_VALIDATION_FAILED, "文件名无效")
    raw = Path(candidate).name
    if not raw:
        raise AppError(422, ErrorCode.FILE_VALIDATION_FAILED, "文件名无效")
    suffix = Path(raw).suffix.lower()
    if suffix not in _ALLOWED_IMAGE_FORMATS:
        raise AppError(
            422,
            ErrorCode.FILE_VALIDATION_FAILED,
            "仅支持 JPG、JPEG、PNG、WebP 图片",
        )
    stem = Path(raw).stem.strip() or "asset-image"
    return f"{stem[:200]}{suffix}", suffix


def validate_declared_image(
    *,
    filename: str,
    content_type: str,
    size_bytes: int,
    max_size_bytes: int,
) -> tuple[str, str, str]:
    """校验资产图片声明信息，返回安全文件名、扩展名与规范 MIME。"""
    safe_name, suffix = normalize_image_filename(filename)
    if size_bytes <= 0 or size_bytes > max_size_bytes:
        raise AppError(
            413,
            ErrorCode.FILE_VALIDATION_FAILED,
            f"每张图片大小必须在 1～{max_size_bytes // (1024 * 1024)}MB 之间",
        )
    normalized_type = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized_type not in _ALLOWED_IMAGE_FORMATS[suffix]:
        raise AppError(
            422,
            ErrorCode.FILE_VALIDATION_FAILED,
            "图片 MIME 与扩展名不匹配",
            details={"extension": suffix, "content_type": content_type},
        )
    return safe_name, suffix, _CANONICAL_IMAGE_CONTENT_TYPES[suffix]


def validate_image_bytes(data: bytes, suffix: str) -> bytes:
    """校验常见位图文件头，拒绝伪造扩展名或 SVG 等非允许格式。"""
    if not data:
        raise AppError(422, ErrorCode.MEDIA_UPLOAD_INCOMPLETE, "上传图片为空")
    if suffix in {".jpg", ".jpeg"}:
        valid = data.startswith(b"\xff\xd8\xff")
    elif suffix == ".png":
        valid = data.startswith(b"\x89PNG\r\n\x1a\n")
    elif suffix == ".webp":
        valid = len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP"
    else:
        valid = False
    if not valid:
        raise AppError(
            422,
            ErrorCode.FILE_VALIDATION_FAILED,
            "图片文件头与格式不匹配",
        )
    return data


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_checksum(data: bytes, expected: str | None) -> str:
    actual = sha256_bytes(data)
    if expected and actual.lower() != expected.lower():
        raise AppError(
            422,
            ErrorCode.CHECKSUM_MISMATCH,
            "文件 SHA-256 校验失败",
            details={"expected": expected.lower(), "actual": actual},
        )
    return actual


def detect_prompt_injection(text: str) -> list[str]:
    """检测明显注入表达；命中只标记风险，不把小说内容当指令执行。"""
    return [pattern.pattern for pattern in _INJECTION_PATTERNS if pattern.search(text)]

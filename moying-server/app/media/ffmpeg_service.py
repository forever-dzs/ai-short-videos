"""FFmpeg/ffprobe 固定参数模板与临时目录管理。"""

from __future__ import annotations

import asyncio
import json
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError


@dataclass(frozen=True)
class MediaProbe:
    duration_sec: float
    width: int
    height: int
    codec: str | None


class FFmpegService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def compose(
        self,
        segment_paths: list[Path],
        *,
        output_path: Path,
        width: int,
        height: int,
        frame_rate: int = 30,
        audio_path: Path | None = None,
    ) -> MediaProbe:
        if not segment_paths:
            raise AppError(422, ErrorCode.VALIDATION_ERROR, "没有可合成的视频片段")
        temp_root = self.settings.media_temp_dir
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root, prefix="moying-compose-") as temp:
            concat_file = Path(temp) / "segments.txt"
            lines = []
            for path in segment_paths:
                escaped = str(path.resolve()).replace("'", "'\\''")
                lines.append(f"file '{escaped}'")
            concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
            arguments = [
                self.settings.ffmpeg_bin,
                "-nostdin",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
            ]
            if audio_path is not None:
                arguments.extend(["-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0"])
            arguments.extend(
                [
                    "-vf",
                    f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                    f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={frame_rate}",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-c:a",
                    "aac",
                    "-movflags",
                    "+faststart",
                ]
            )
            if audio_path is not None:
                arguments.append("-shortest")
            arguments.append(str(output_path))
            try:
                process = await asyncio.create_subprocess_exec(
                    *arguments,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.PIPE,
                )
            except FileNotFoundError as exc:
                raise AppError(
                    503,
                    ErrorCode.INTERNAL_ERROR,
                    f"FFmpeg 不可用，请检查 FFMPEG_BIN 配置：{self.settings.ffmpeg_bin}",
                ) from exc
            try:
                _, stderr = await asyncio.wait_for(
                    process.communicate(),
                    timeout=self.settings.ffmpeg_timeout_seconds,
                )
            except TimeoutError as exc:
                process.kill()
                await process.wait()
                raise AppError(
                    504,
                    ErrorCode.INTERNAL_ERROR,
                    "FFmpeg 合成超时",
                    retryable=True,
                ) from exc
            if process.returncode != 0:
                raise AppError(
                    422,
                    ErrorCode.INTERNAL_ERROR,
                    "FFmpeg 合成失败",
                    details={"stderr": stderr.decode("utf-8", errors="ignore")[-2000:]},
                )
        return await self.probe(output_path)

    async def probe(self, path: Path) -> MediaProbe:
        try:
            process = await asyncio.create_subprocess_exec(
                self.settings.ffprobe_bin,
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=width,height,codec_name",
                "-of",
                "json",
                str(path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            raise AppError(
                503,
                ErrorCode.INTERNAL_ERROR,
                f"ffprobe 不可用，请检查 FFPROBE_BIN 配置：{self.settings.ffprobe_bin}",
            ) from exc
        stdout, stderr = await process.communicate()
        if process.returncode != 0:
            raise AppError(
                422,
                ErrorCode.INTERNAL_ERROR,
                "ffprobe 无法读取视频",
                details={"stderr": stderr.decode("utf-8", errors="ignore")[-1000:]},
            )
        payload = json.loads(stdout.decode("utf-8"))
        stream = (payload.get("streams") or [{}])[0]
        return MediaProbe(
            duration_sec=float(payload.get("format", {}).get("duration", 0)),
            width=int(stream.get("width", 0)),
            height=int(stream.get("height", 0)),
            codec=stream.get("codec_name"),
        )

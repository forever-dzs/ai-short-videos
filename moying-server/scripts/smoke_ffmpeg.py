"""真实 FFmpeg 双片段合成冒烟；仅在安装 ffmpeg/ffprobe 的环境运行。"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from app.core.config import Settings
from app.media.ffmpeg_service import FFmpegService


async def main() -> None:
    settings = Settings(media_temp_dir=Path(tempfile.gettempdir()) / "moying-ffmpeg-smoke")
    settings.media_temp_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=settings.media_temp_dir) as temp:
        root = Path(temp)
        sources: list[Path] = []
        for index, color in enumerate(("red", "blue"), start=1):
            path = root / f"{index}.mp4"
            process = await asyncio.create_subprocess_exec(
                settings.ffmpeg_bin,
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c={color}:s=160x90:r=24",
                "-t",
                "1",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(path),
            )
            await process.communicate()
            if process.returncode != 0:
                raise RuntimeError("FFmpeg 测试片段生成失败")
            sources.append(path)
        probe = await FFmpegService(settings).compose(
            sources,
            output_path=root / "episode.mp4",
            width=1080,
            height=1920,
            frame_rate=30,
        )
        print(
            "ffmpeg_compose=ok "
            f"duration={probe.duration_sec:.2f} "
            f"size={probe.width}x{probe.height} codec={probe.codec}"
        )


if __name__ == "__main__":
    asyncio.run(main())

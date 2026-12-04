"""
Video generation service using FFmpeg.
Combines an image with audio to create a video.
Uses thread executor (run_in_executor) because asyncio.create_subprocess_exec
does not work on Windows with uvicorn's SelectorEventLoop.
"""

import asyncio
import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

FADE_DURATION = 2.0
OUTPUT_FPS = 2        # still image — 2fps is visually identical but ~12x faster to encode
OUTPUT_WIDTH = 1280
OUTPUT_HEIGHT = 720


def _ffmpeg_run(cmd: list[str]) -> tuple[int, str]:
    """Run FFmpeg synchronously in a thread. Returns (returncode, stderr)."""
    result = subprocess.run(cmd, capture_output=True, timeout=600)
    stderr = result.stderr.decode(errors="replace")
    return result.returncode, stderr


async def generate_video(
    image_path: Path,
    audio_path: Path,
    output_mp4: Path,
    width: int = OUTPUT_WIDTH,
    height: int = OUTPUT_HEIGHT,
) -> Path | None:
    """
    Generate a video from an image + audio.
    Runs FFmpeg in a thread executor to avoid blocking asyncio on Windows.
    """
    if not image_path.exists():
        logger.error(f"[video] Image not found: {image_path}")
        return None

    if not audio_path.exists():
        logger.error(f"[video] Audio not found: {audio_path}")
        return None

    cmd = [
        "ffmpeg",
        "-loop", "1",
        "-framerate", str(OUTPUT_FPS),
        "-i", str(image_path),
        "-i", str(audio_path),
        "-filter_complex",
        (
            f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
            f"fade=t=in:st=0:d={FADE_DURATION}[v];"
            f"[1:a]anull[a]"
        ),
        "-map", "[v]",
        "-map", "[a]",
        "-r", str(OUTPUT_FPS),
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-crf", "28",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-y",
        str(output_mp4),
    ]

    logger.info(f"[video] Audio: {audio_path.name} (exists={audio_path.exists()})")
    logger.info(f"[video] Image: {image_path.name} (exists={image_path.exists()})")
    logger.info(f"[video] Output: {output_mp4.name}")
    logger.info(f"[video] Starting FFmpeg (thread executor) at {OUTPUT_FPS}fps ultrafast...")

    try:
        loop = asyncio.get_event_loop()
        returncode, stderr = await loop.run_in_executor(None, _ffmpeg_run, cmd)

        if returncode != 0:
            logger.error(f"[video] FFmpeg failed (rc={returncode}):\n{stderr[-3000:]}")
            return None

        logger.info(f"[video] FFmpeg completed successfully (rc=0)")

        if output_mp4.exists() and output_mp4.stat().st_size > 0:
            size_mb = output_mp4.stat().st_size / (1024 * 1024)
            logger.info(f"[video] Done: {output_mp4.name} ({size_mb:.1f} MB)")
            return output_mp4

        logger.error("[video] Output file missing or empty after FFmpeg completed")
        return None

    except FileNotFoundError:
        logger.error("[video] FFmpeg not found in PATH")
        return None
    except subprocess.TimeoutExpired:
        logger.error("[video] FFmpeg timed out after 600s")
        return None
    except Exception as e:
        logger.exception(f"[video] Unexpected error: {e}")
        return None



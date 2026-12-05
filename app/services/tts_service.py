"""
Orchestrator for multi-provider TTS chunked synthesis.

Delegates actual audio generation to TTSProvider implementations
in tts_providers.py.  This module handles:
  - Concurrency control (asyncio.Semaphore)
  - Progress callbacks
  - Merging MP3 chunks
  - Writing the final output file
"""
import asyncio
import logging
import math
from pathlib import Path

from app.services.tts_providers import (
    get_tts_provider,
    TTSProvider,
)
from app.services.audio_merge import apply_boundary_fades

logger = logging.getLogger(__name__)


def estimate_tts_usage(chunks: list[str], provider: str, style_instructions: str = "", accent: str = "") -> int:
    """Match provider per-chunk token-equivalent accounting before synthesis."""
    style = style_instructions
    if accent.strip() and provider == "gemini":
        style = (style + "\n" if style else "") + f"Accent: {accent.strip()}"
    if provider == "gemini":
        return sum(math.ceil((len(chunk) + len(style)) / 4) for chunk in chunks)
    return sum(math.ceil(len(chunk) / 4) for chunk in chunks)


async def synthesize_chunks(
    chunks: list[str],
    chunks_dir: Path,
    job_id: str,
    voice_name: str = "Algenib",
    model: str = "",
    provider: str = "gemini",
    language_code: str = "en-US",
    style_instructions: str = "",
    accent: str = "",
    speed: float = 1.0,
    pitch: float = 0.0,
    concurrency: int = 10,
    progress_callback=None,
) -> tuple[Path, int]:
    """Synthesize multiple text chunks via the selected TTS provider.

    Returns (path_to_audio_file, total_tokens_used).
    """
    tts: TTSProvider = get_tts_provider(provider, model=model)

    semaphore = asyncio.Semaphore(concurrency)
    audio_results: list[bytes | None] = [None] * len(chunks)
    token_counts: list[int] = [0] * len(chunks)
    completed = 0

    style = style_instructions
    if accent.strip() and provider == "gemini":
        style = (style + "\n" if style else "") + f"Accent: {accent.strip()}"

    async def _process(idx: int, chunk: str):
        nonlocal completed
        async with semaphore:
            audio_bytes, tokens = await tts.synthesize_chunk(
                text=chunk,
                voice=voice_name,
                language_code=language_code,
                speed=speed,
                pitch=pitch,
                style=style,
                chunk_idx=idx,
                total_chunks=len(chunks),
                max_retries=2,
            )
            audio_results[idx] = audio_bytes
            token_counts[idx] = tokens
            completed += 1
            if progress_callback:
                await progress_callback(completed, len(chunks), idx)

    tasks = [_process(i, c) for i, c in enumerate(chunks)]
    await asyncio.gather(*tasks)

    missing = [i for i, b in enumerate(audio_results) if b is None]
    if missing:
        raise RuntimeError(f"Chunks {missing} failed — audio incomplete")

    total_tokens = sum(token_counts)

    fmt = tts.output_format()
    if fmt == "wav":
        # audio_results contains raw PCM chunks — apply boundary fades then wrap in one WAV
        faded_chunks = apply_boundary_fades(
            pcm_chunks=audio_results,  # type: ignore[arg-type]
            sample_width=2,
            n_channels=1,
            sample_rate=24000,
        )
        combined_pcm = b"".join(faded_chunks)
        from app.services.tts_providers import pcm_to_wav
        wav_bytes = pcm_to_wav(combined_pcm, sample_rate=24000, channels=1, sample_width=2)
        out_path = chunks_dir / f"{job_id}.wav"
        out_path.write_bytes(wav_bytes)
        logger.info(f"Assembled {len(chunks)} PCM chunks → WAV {out_path.name} ({len(wav_bytes)} bytes)")
    else:
        combined = b"".join(audio_results)  # type: ignore[arg-type]
        out_path = chunks_dir / f"{job_id}.mp3"
        out_path.write_bytes(combined)
        logger.info(f"Merged {len(chunks)} MP3 chunks → {out_path.name} ({len(combined)} bytes)")

    return out_path, total_tokens

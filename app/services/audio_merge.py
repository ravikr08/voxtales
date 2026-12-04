import asyncio
import io
import logging
import struct
import wave
from pathlib import Path

import lameenc

FADE_MS = 15  # milliseconds of linear fade applied at each chunk boundary


def _apply_fade(
    pcm: bytes,
    sample_width: int,
    n_channels: int,
    fade_frames: int,
    fade_in: bool,
) -> bytes:
    """Apply a linear fade-in or fade-out over `fade_frames` frames of raw PCM."""
    frame_size = sample_width * n_channels
    total_frames = len(pcm) // frame_size
    n = min(fade_frames, total_frames)
    data = bytearray(pcm)

    for i in range(n):
        factor = i / n if fade_in else (n - i) / n
        frame_idx = i if fade_in else (total_frames - n + i)
        offset = frame_idx * frame_size
        for ch in range(n_channels):
            pos = offset + ch * sample_width
            if sample_width == 2:
                s = struct.unpack_from("<h", data, pos)[0]
                s = int(s * factor)
                struct.pack_into("<h", data, pos, max(-32768, min(32767, s)))
            elif sample_width == 1:  # unsigned 8-bit
                s = struct.unpack_from("<B", data, pos)[0] - 128
                s = int(s * factor)
                struct.pack_into("<B", data, pos, max(0, min(255, s + 128)))

    return bytes(data)


def apply_boundary_fades(
    pcm_chunks: list[bytes],
    sample_width: int,
    n_channels: int,
    sample_rate: int,
    fade_ms: int = FADE_MS,
) -> list[bytes]:
    """Apply fade-out to the tail of each chunk and fade-in to the head of the next.
    Call this before concatenating raw PCM chunks to eliminate boundary clicks.
    """
    if len(pcm_chunks) <= 1:
        return pcm_chunks
    fade_frames = int(sample_rate * fade_ms / 1000)
    faded: list[bytes] = []
    for idx, chunk in enumerate(pcm_chunks):
        if idx > 0:
            chunk = _apply_fade(chunk, sample_width, n_channels, fade_frames, fade_in=True)
        if idx < len(pcm_chunks) - 1:
            chunk = _apply_fade(chunk, sample_width, n_channels, fade_frames, fade_in=False)
        faded.append(chunk)
    return faded

logger = logging.getLogger(__name__)

MP3_BITRATE = 192  # kbps — never below 128k


def _wav_bytes_to_mp3(wav_bytes: bytes, bitrate: int = MP3_BITRATE) -> bytes:
    """Convert in-memory WAV bytes → MP3 bytes using lameenc (no ffmpeg)."""
    buf = io.BytesIO(wav_bytes)
    with wave.open(buf, "rb") as wf:
        n_channels = wf.getnchannels()
        sample_rate = wf.getframerate()
        pcm_data = wf.readframes(wf.getnframes())

    encoder = lameenc.Encoder()
    encoder.set_bit_rate(bitrate)
    encoder.set_in_sample_rate(sample_rate)
    encoder.set_channels(n_channels)
    encoder.set_quality(2)  # 2 = highest LAME quality

    mp3_data = encoder.encode(pcm_data)
    mp3_data += encoder.flush()
    return mp3_data


async def convert_wav_to_mp3(wav_path: Path, output_path: Path, bitrate: int = MP3_BITRATE, keep_wav: bool = False) -> Path:
    """Convert a WAV file to MP3 at the given bitrate using lameenc. Returns output path."""
    wav_bytes = wav_path.read_bytes()
    mp3_bytes = await asyncio.to_thread(_wav_bytes_to_mp3, wav_bytes, bitrate)
    output_path.write_bytes(mp3_bytes)
    if not keep_wav:
        wav_path.unlink(missing_ok=True)
    logger.info(f"Converted {wav_path.name} → {output_path.name} ({len(mp3_bytes)} bytes, {bitrate}kbps)")
    return output_path


async def merge_audio_files(
    input_files: list[Path],
    output_path: Path,
    bitrate: int = MP3_BITRATE,
) -> Path:
    """Merge multiple WAV files into a single MP3 using pure Python.

    Steps:
      1. Read and concatenate PCM frames from all WAV chunks (wave module)
      2. Encode the combined PCM → MP3 at the given bitrate (lameenc)
    """
    if not input_files:
        raise ValueError("No input files to merge")

    if len(input_files) == 1:
        return await convert_wav_to_mp3(input_files[0], output_path, bitrate)

    def _merge_and_encode() -> bytes:
        params = None
        pcm_frames: list[bytes] = []
        for fp in input_files:
            with wave.open(str(fp), "rb") as wf:
                if params is None:
                    params = wf.getparams()
                pcm_frames.append(wf.readframes(wf.getnframes()))

        # Apply fade-out at the end of every chunk except the last,
        # and fade-in at the start of every chunk except the first.
        # This eliminates the DC-offset click at join boundaries.
        fade_frames = int(params.framerate * FADE_MS / 1000)
        faded: list[bytes] = []
        for idx, chunk in enumerate(pcm_frames):
            if idx > 0:
                chunk = _apply_fade(chunk, params.sampwidth, params.nchannels, fade_frames, fade_in=True)
            if idx < len(pcm_frames) - 1:
                chunk = _apply_fade(chunk, params.sampwidth, params.nchannels, fade_frames, fade_in=False)
            faded.append(chunk)

        combined_pcm = b"".join(faded)

        encoder = lameenc.Encoder()
        encoder.set_bit_rate(bitrate)
        encoder.set_in_sample_rate(params.framerate)
        encoder.set_channels(params.nchannels)
        encoder.set_quality(2)

        mp3_data = encoder.encode(combined_pcm)
        mp3_data += encoder.flush()
        return mp3_data

    logger.info(f"Merging {len(input_files)} WAV files → MP3 ({bitrate}kbps, lameenc)…")
    mp3_bytes = await asyncio.to_thread(_merge_and_encode)
    output_path.write_bytes(mp3_bytes)
    logger.info(f"Merge complete: {output_path.name} ({len(mp3_bytes)} bytes)")
    return output_path


async def cleanup_chunk_files(chunk_files: list[Path]):
    """Remove temporary chunk audio files."""
    for f in chunk_files:
        try:
            f.unlink(missing_ok=True)
        except OSError as e:
            logger.warning(f"Failed to delete {f}: {e}")


# ---------------------------------------------------------------------------
# Background music mixing (ffmpeg)
# ---------------------------------------------------------------------------

# Intensity → dB reduction (simpler and more predictable than linear multipliers)
INTENSITY_DB: dict[str, float] = {
    "low": -20.0,     # barely audible
    "medium": -14.0,  # present but subtle
    "high": -8.0,     # clearly audible
}


def _ffmpeg_mix(
    narration_wav: Path,
    bg_path: Path,
    out_mp3: Path,
    volume_db: float,
    ducking: bool,
) -> None:
    """FFmpeg mixing pipeline."""
    import subprocess

    if ducking:
        filter_complex = (
            f"[0:a]asplit=2[narr][narr_sc];"
            f"[1:a]volume={volume_db}dB[bg_vol];"
            f"[narr_sc][bg_vol]sidechaincompress="
            f"threshold=0.02:ratio=4:attack=200:release=1000:makeup=1[bg_duck];"
            f"[narr][bg_duck]amix=inputs=2:duration=first:normalize=0[out]"
        )
    else:
        filter_complex = (
            f"[1:a]volume={volume_db}dB[bg];"
            f"[0:a][bg]amix=inputs=2:duration=first:normalize=0[out]"
        )

    cmd = [
        "ffmpeg", "-y",
        "-i", str(narration_wav),
        "-stream_loop", "-1", "-i", str(bg_path),
        "-filter_complex", filter_complex,
        "-map", "[out]",
        "-c:a", "libmp3lame",
        "-b:a", "192k",
        "-ar", "44100",
        str(out_mp3),
    ]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        stderr = result.stderr.decode(errors="replace").strip()
        raise RuntimeError(stderr)


async def mix_with_background(
    wav_path: Path,
    bg_path: Path,
    output_mp3: Path,
    intensity: str = "low",
    ducking: bool = False,
) -> Path | None:
    volume_db = INTENSITY_DB.get(intensity, INTENSITY_DB["low"])
    try:
        await asyncio.to_thread(_ffmpeg_mix, wav_path, bg_path, output_mp3, volume_db, ducking)
        logger.info(
            f"BG mix → {output_mp3.name} | bg={bg_path.name} "
            f"intensity={intensity} ({volume_db} dB) ducking={ducking}"
        )
        return output_mp3
    except Exception as exc:
        logger.error(f"Background mix FAILED: {exc}")
        if output_mp3.exists():
            output_mp3.unlink(missing_ok=True)
        return None


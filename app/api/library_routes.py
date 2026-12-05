"""
Library API routes — CRUD for saved stories and their audio attachments.
Prefix: /api/library
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app.api.access import require_access_key
from app.models.schemas import (
    AudioFile,
    LibraryGenerateRequest,
    LibraryStory,
    SaveAudioRequest,
    SaveStoryRequest,
    JobStatus,
)
from app.services import library_service as lib
from app.services.tts_service import estimate_tts_usage
from app.services.chunking import chunk_text
from app.services.quota_service import reserve_tokens, settle_tokens, release_tokens, enforce_rate_limit, increment_counters
from app.utils.helpers import get_audio_output_dir, get_chunks_dir, get_output_dir

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/library", tags=["library"])

# ── In-memory tracking for library-triggered generation jobs ──
_lib_jobs: dict[str, JobStatus] = {}
_lib_tasks: dict[str, asyncio.Task] = {}
_lib_job_owners: dict[str, str] = {}


# ── Stories ────────────────────────────────────────────────────

@router.post("/stories", response_model=LibraryStory)
async def create_story(req: SaveStoryRequest, username: str = Depends(require_access_key)):
    return await lib.create_story(username, req)


@router.get("/stories", response_model=list[LibraryStory])
async def list_stories(username: str = Depends(require_access_key)):
    return await lib.get_all_stories(username)


@router.get("/stories/{story_id}", response_model=LibraryStory)
async def get_story(story_id: str, username: str = Depends(require_access_key)):
    story = await lib.get_story(username, story_id)
    if not story:
        raise HTTPException(404, "Story not found")
    return story


@router.delete("/stories/{story_id}")
async def delete_story(story_id: str, username: str = Depends(require_access_key)):
    story = await lib.delete_story(username, story_id)
    if not story:
        raise HTTPException(404, "Story not found")
    # Delete all audio files from disk
    audio_dir = get_audio_output_dir() / username
    for af in story.audio_files:
        (audio_dir / af.filename).unlink(missing_ok=True)
    return {"detail": "Deleted", "audio_files_removed": len(story.audio_files)}


# ── Audio attachments ──────────────────────────────────────────

@router.post("/stories/{story_id}/audio", response_model=LibraryStory)
async def attach_audio(
    story_id: str,
    req: SaveAudioRequest,
    job_id: str,
    username: str = Depends(require_access_key),
):
    """Save audio from a completed job and attach it to a library story."""
    # Import job registry from main routes
    from app.api.routes import _jobs

    story = await lib.get_story(username, story_id)
    if not story:
        raise HTTPException(404, "Story not found")

    from app.api.routes import _job_owners
    job = _jobs.get(job_id)
    if not job or _job_owners.get(job_id) != username or job.status != "done":
        raise HTTPException(400, "Job not done or not found")

    if req.format == "mp3":
        if not job.output_file or not Path(job.output_file).exists():
            raise HTTPException(404, "MP3 file not found")
        source = Path(job.output_file)
    else:
        if not job.wav_file or not Path(job.wav_file).exists():
            raise HTTPException(404, "WAV master not found")
        source = Path(job.wav_file)

    audio = await lib.save_audio_file(
        source_path=source,
        voice=req.voice,
        provider=req.provider,
        model=req.model,
        speed=req.speed,
        fmt=req.format,
        uid=username,
    )
    updated = await lib.add_audio_to_story(username, story_id, audio)
    if not updated:
        raise HTTPException(500, "Failed to attach audio")
    return updated


@router.delete("/stories/{story_id}/audio/{audio_id}")
async def delete_audio(story_id: str, audio_id: str, username: str = Depends(require_access_key)):
    updated, removed = await lib.remove_audio_from_story(username, story_id, audio_id)
    if updated is None:
        raise HTTPException(404, "Story not found")
    if removed is None:
        raise HTTPException(404, "Audio entry not found")
    # Delete file from disk
    (get_audio_output_dir() / removed.filename).unlink(missing_ok=True)
    return {"detail": "Deleted", "filename": removed.filename}


# ── Serve saved audio ─────────────────────────────────────────

@router.get("/audio/{filename}")
async def serve_audio(filename: str, username: str = Depends(require_access_key)):
    if Path(filename).name != filename or chr(92) in filename:
        raise HTTPException(404, "File not found")
    path = get_audio_output_dir() / username / filename
    if not path.exists():
        raise HTTPException(404, "File not found")
    media = "audio/mpeg" if filename.endswith(".mp3") else "audio/wav"
    return FileResponse(path, media_type=media, filename=filename)


# ── Generate new audio for a library story ────────────────────

@router.post("/stories/{story_id}/generate", response_model=JobStatus)
async def generate_for_story(
    story_id: str,
    req: LibraryGenerateRequest,
    username: str = Depends(require_access_key),
):
    """Start TTS for a library story; auto-attaches the audio when done."""
    enforce_rate_limit(username, "tts_generation", limit=5, window_seconds=60)
    story = await lib.get_story(username, story_id)
    if not story:
        raise HTTPException(404, "Story not found")
    if not story.text.strip():
        raise HTTPException(400, "Story text is empty")

    chunks = chunk_text(story.text, max_chars=req.chunk_size)
    estimated_units = estimate_tts_usage(chunks, req.provider, req.style_instructions, req.accent)
    reservation_id = reserve_tokens(username, estimated_units)
    job_id = uuid.uuid4().hex[:12]
    job = JobStatus(job_id=job_id, status="pending", chunks_total=0, chunks_done=0)
    _lib_jobs[job_id] = job
    _lib_job_owners[job_id] = username

    task = asyncio.create_task(
        _run_library_generation(job_id, story_id, story.text, req, username, reservation_id)
    )
    _lib_tasks[job_id] = task
    return job


@router.get("/jobs/{job_id}", response_model=JobStatus)
async def lib_job_status(job_id: str, username: str = Depends(require_access_key)):
    job = _lib_jobs.get(job_id)
    if not job or _lib_job_owners.get(job_id) != username:
        raise HTTPException(404, "Job not found")
    return job


@router.post("/jobs/{job_id}/abort")
async def abort_lib_job(job_id: str, username: str = Depends(require_access_key)):
    job = _lib_jobs.get(job_id)
    if not job or _lib_job_owners.get(job_id) != username:
        raise HTTPException(404, "Job not found")
    task = _lib_tasks.get(job_id)
    if task and not task.done():
        task.cancel()
    job.status = "aborted"
    return {"detail": "Aborted"}


# ── Background task ────────────────────────────────────────────

async def _run_library_generation(
    job_id: str,
    story_id: str,
    text: str,
    req: LibraryGenerateRequest,
    username: str,
    reservation_id: str,
):
    from app.services.chunking import chunk_text
    from app.services.tts_service import synthesize_chunks
    from app.services.audio_merge import convert_wav_to_mp3

    job = _lib_jobs[job_id]
    quota_settled = False
    try:
        job.status = "processing"
        chunks = chunk_text(text, max_chars=req.chunk_size)
        job.chunks_total = len(chunks)

        if not chunks:
            release_tokens(username, reservation_id)
            job.status = "error"
            job.error = "No text to process"
            return

        chunks_dir = get_chunks_dir()
        output_dir = get_output_dir()

        async def on_progress(done: int, total: int, chunk_idx: int):
            job.chunks_done = done
            job.current_chunk = chunk_idx

        wav_path, total_tokens = await synthesize_chunks(
            chunks=chunks,
            chunks_dir=chunks_dir,
            job_id=job_id,
            voice_name=req.voice_name,
            model=req.model,
            provider=req.provider,
            language_code=req.language_code,
            style_instructions=req.style_instructions,
            accent=req.accent,
            speed=req.speed,
            pitch=req.pitch,
            concurrency=req.concurrency,
            progress_callback=on_progress,
        )

        if wav_path.suffix == ".wav":
            job.wav_file = str(wav_path)

        # Mix background music only when the user opted in
        if req.bg_enabled and wav_path.suffix == ".wav":
            from app.services.audio_merge import mix_with_background
            from app.utils.helpers import get_background_music_path, get_bg_uploads_dir
            bg_path: Path | None = None
            if req.bg_file_id:
                if Path(req.bg_file_id).name != req.bg_file_id or chr(92) in req.bg_file_id:
                    raise HTTPException(400, "Invalid background file ID")
                candidate = get_bg_uploads_dir() / username / req.bg_file_id
                if candidate.exists():
                    bg_path = candidate
            if bg_path is None:
                bg_path = get_background_music_path()
            if bg_path:
                job.status = "mixing"
                output_path = output_dir / f"narration_{job_id}.mp3"
                mixed = await mix_with_background(
                    wav_path, bg_path, output_path,
                    intensity=req.bg_intensity,
                    ducking=req.bg_ducking,
                )
                if mixed:
                    job.output_file = str(output_path)
                    job.bg_mixed = True
                    if output_path.exists():
                        audio = await lib.save_audio_file(
                            source_path=output_path,
                            voice=req.voice_name,
                            provider=req.provider,
                            model=req.model,
                            speed=req.speed,
                            fmt="mp3",
                            uid=username,
                        )
                        await lib.add_audio_to_story(username, story_id, audio)
                    job.status = "done"
                    job.chunks_done = job.chunks_total
                    settle_tokens(username, reservation_id, total_tokens)
                    quota_settled = True
                    increment_counters(username, narrations=1)
                    logger.info(f"[Library] Job {job_id} complete (bg mix) for story {story_id}")
                    return
                # mix failed → fall through to plain conversion

        job.status = "merging"
        output_path = output_dir / f"narration_{job_id}.mp3"
        if wav_path.suffix == ".mp3":
            wav_path.rename(output_path)
        else:
            await convert_wav_to_mp3(wav_path, output_path, keep_wav=True)

        job.output_file = str(output_path)

        # Auto-attach as MP3 to the story
        if output_path.exists():
            audio = await lib.save_audio_file(
                source_path=output_path,
                voice=req.voice_name,
                provider=req.provider,
                model=req.model,
                speed=req.speed,
                fmt="mp3",
                uid=username,
            )
            await lib.add_audio_to_story(username, story_id, audio)

        job.status = "done"
        job.chunks_done = job.chunks_total
        settle_tokens(username, reservation_id, total_tokens)
        quota_settled = True
        increment_counters(username, narrations=1)
        logger.info(f"[Library] Job {job_id} complete for story {story_id}")

    except asyncio.CancelledError:
        if not quota_settled:
            release_tokens(username, reservation_id)
        job.status = "aborted"
        job.error = "Aborted by user"
    except Exception as e:
        if not quota_settled:
            release_tokens(username, reservation_id)
        logger.exception(f"[Library] Job {job_id} failed")
        job.status = "error"
        job.error = str(e)

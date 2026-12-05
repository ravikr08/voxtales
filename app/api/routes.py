import asyncio
import json
import logging
import subprocess
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse, StreamingResponse
from PIL import Image

from app.api.access import require_access_key
from app.models.schemas import TTSRequest, StoryRequest, ChunkPreview, JobStatus, SaveAudioRequest, VideoGenerateRequest, VideoJobStatus
from app.services.chunking import chunk_text, estimate_audio_duration
from app.services.tts_service import synthesize_chunks, estimate_tts_usage
from app.services.tts_providers import get_available_voices, PROVIDER_NAMES
from app.services.audio_merge import convert_wav_to_mp3, cleanup_chunk_files, mix_with_background
from app.services.video_generation import generate_video
from app.services.story_service import generate_story_stream
from app.services.quota_service import increment_counters
from app.services.quota_service import reserve_tokens, settle_tokens, release_tokens, get_user_stats, reserve_video_generation, enforce_rate_limit
from app.services.library_service import save_audio_file
from app.utils.helpers import get_output_dir, get_video_output_dir, get_chunks_dir, get_background_music_path, get_bg_uploads_dir

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["tts"])

# In-memory job tracking
_jobs: dict[str, JobStatus] = {}
_tasks: dict[str, asyncio.Task] = {}
_video_jobs: dict[str, VideoJobStatus] = {}
_video_tasks: dict[str, asyncio.Task] = {}
_job_owners: dict[str, str] = {}
_video_job_owners: dict[str, str] = {}


@router.post("/generate-story")
async def generate_story(req: StoryRequest, username: str = Depends(require_access_key)):
    """Stream-generate a story using Vertex AI, within the user's shared allowance."""
    enforce_rate_limit(username, "story_generation", limit=3, window_seconds=60)
    remaining = get_user_stats(username)["tokens_remaining"]
    if remaining <= 0:
        raise HTTPException(status_code=429, detail="Your 1,500-token allowance has been used.")
    reservation_id = reserve_tokens(username, remaining)

    def stream():
        usage = {"tokens": 0}
        settled = False
        try:
            for text_chunk in generate_story_stream(
                genre=req.genre,
                language=req.language,
                length=req.length,
                custom_prompt=req.custom_prompt,
                usage_callback=lambda value: usage.update(tokens=max(0, int(value))),
            ):
                yield f"data: {json.dumps({'text': text_chunk})}\n\n"
            charged = settle_tokens(username, reservation_id, usage["tokens"])
            settled = True
            increment_counters(username, stories=1)
            yield f"data: {json.dumps({'done': True, 'tokens': charged})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"
        finally:
            if not settled:
                try:
                    if usage["tokens"] > 0:
                        settle_tokens(username, reservation_id, usage["tokens"])
                    else:
                        release_tokens(username, reservation_id)
                except Exception:
                    release_tokens(username, reservation_id)
    return StreamingResponse(stream(), media_type="text/event-stream")


@router.post("/preview-chunks", response_model=ChunkPreview)
async def preview_chunks(req: TTSRequest, username: str = Depends(require_access_key)):
    """Preview how text will be chunked without generating audio."""
    chunks = chunk_text(req.text, max_chars=req.chunk_size)
    duration = estimate_audio_duration(req.text)
    return ChunkPreview(
        total_chunks=len(chunks),
        chunk_sizes=[len(c) for c in chunks],
        estimated_duration_secs=duration,
    )


@router.get("/voices")
async def list_voices(provider: str = "gemini", language_code: str = "en-US", username: str = Depends(require_access_key)):
    """Return available voices for the selected TTS provider and language."""
    if provider not in PROVIDER_NAMES:
        raise HTTPException(400, f"Unknown provider: {provider}. Choose from {PROVIDER_NAMES}")
    try:
        # list_voices is a blocking gRPC call — run off the event loop thread
        voices = await asyncio.to_thread(get_available_voices, provider, language_code)
    except Exception as e:
        raise HTTPException(500, f"Failed to fetch voices: {e}")
    return {"provider": provider, "language_code": language_code, "voices": voices}


@router.post("/upload-bg")
async def upload_bg_music(file: UploadFile = File(...), username: str = Depends(require_access_key)):
    """Accept a user-uploaded background music file and store it temporarily.

    Returns a ``bg_file_id`` that can be passed to /api/generate or
    /api/library/stories/{id}/generate as ``bg_file_id``.
    """
    enforce_rate_limit(username, "background_upload", limit=3, window_seconds=600)
    allowed_exts = {".mp3", ".wav", ".ogg", ".flac", ".m4a"}
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in allowed_exts:
        raise HTTPException(400, f"Unsupported file type '{suffix}'. Allowed: {', '.join(sorted(allowed_exts))}")

    bg_id = uuid.uuid4().hex[:16]
    user_bg_dir = get_bg_uploads_dir() / username
    user_bg_dir.mkdir(parents=True, exist_ok=True)
    dest = user_bg_dir / f"{bg_id}{suffix}"
    content = await file.read(50 * 1024 * 1024 + 1)
    if len(content) > 50 * 1024 * 1024:  # 50 MB cap
        raise HTTPException(413, "Background file too large (max 50 MB)")
    dest.write_bytes(content)
    logger.info(f"bg upload: {file.filename!r} → {dest.name} ({len(content)} bytes, user={username})")
    return {"bg_file_id": bg_id + suffix, "filename": file.filename, "size_bytes": len(content)}


@router.post("/generate", response_model=JobStatus)
async def generate_audio(req: TTSRequest, username: str = Depends(require_access_key)):
    """Start TTS generation as a background task."""
    enforce_rate_limit(username, "tts_generation", limit=5, window_seconds=60)
    if not req.text.strip():
        raise HTTPException(400, "Text is empty")

    chunks = chunk_text(req.text, max_chars=req.chunk_size)
    estimated_units = estimate_tts_usage(chunks, req.provider, req.style_instructions, req.accent)
    reservation_id = reserve_tokens(username, estimated_units)
    job_id = uuid.uuid4().hex[:12]
    job = JobStatus(job_id=job_id, status="pending", chunks_total=0, chunks_done=0)
    _jobs[job_id] = job
    _job_owners[job_id] = username

    task = asyncio.create_task(_run_generation(job_id, req, username, reservation_id))
    _tasks[job_id] = task
    return job


@router.post("/abort/{job_id}")
async def abort_job(job_id: str, username: str = Depends(require_access_key)):
    """Abort a running generation job."""
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if _job_owners.get(job_id) != username:
        raise HTTPException(404, "Job not found")
    if job.status not in ("pending", "processing", "merging"):
        raise HTTPException(400, f"Job is already {job.status}")
    task = _tasks.get(job_id)
    if task and not task.done():
        task.cancel()
    job.status = "aborted"
    job.error = "Aborted by user"
    return {"detail": "Aborted"}


@router.get("/status/{job_id}", response_model=JobStatus)
async def get_status(job_id: str, username: str = Depends(require_access_key)):
    """Poll job status."""
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if _job_owners.get(job_id) != username:
        raise HTTPException(404, "Job not found")
    return job


@router.get("/download/{job_id}")
async def download_audio(job_id: str, username: str = Depends(require_access_key)):
    """Download the final merged MP3."""
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if _job_owners.get(job_id) != username:
        raise HTTPException(404, "Job not found")
    if job.status != "done" or not job.output_file:
        raise HTTPException(400, "Audio not ready yet")

    path = Path(job.output_file)
    if not path.exists():
        raise HTTPException(404, "Audio file not found on disk")

    return FileResponse(
        path,
        media_type="audio/mpeg",
        filename=f"narration_{job_id}.mp3",
    )


@router.post("/save-audio/{job_id}")
async def save_audio(job_id: str, req: SaveAudioRequest, username: str = Depends(require_access_key)):
    """Copy the job's MP3 or WAV to output/audio/ with a datetime-stamped name.

    Returns {filename, url} so the frontend can trigger a browser download.
    """
    job = _jobs.get(job_id)
    if not job or _job_owners.get(job_id) != username:
        raise HTTPException(404, "Job not found")
    if job.status != "done":
        raise HTTPException(400, "Job not complete yet")

    if req.format == "mp3":
        if not job.output_file or not Path(job.output_file).exists():
            raise HTTPException(404, "MP3 file not found")
        source = Path(job.output_file)
    else:  # wav
        if not job.wav_file or not Path(job.wav_file).exists():
            raise HTTPException(404, "WAV master not found — job may have been cleaned up")
        source = Path(job.wav_file)

    audio = await save_audio_file(
        source_path=source,
        voice=req.voice,
        provider=req.provider,
        model=req.model,
        speed=req.speed,
        fmt=req.format,
        uid=username,
    )
    return {"filename": audio.filename, "url": f"/api/audio/{audio.filename}"}


@router.get("/audio/{filename}")
async def serve_saved_audio(filename: str, username: str = Depends(require_access_key)):
    """Serve a named audio file from output/audio/."""
    from app.utils.helpers import get_audio_output_dir
    if Path(filename).name != filename or "\\" in filename:
        raise HTTPException(404, "File not found")
    path = get_audio_output_dir() / username / filename
    if not path.exists():
        raise HTTPException(404, "File not found")
    media = "audio/mpeg" if filename.endswith(".mp3") else "audio/wav"
    return FileResponse(path, media_type=media, filename=filename)


@router.get("/download-chunk/{job_id}/{chunk_idx}")
async def download_chunk(job_id: str, chunk_idx: int, username: str = Depends(require_access_key)):
    """Download an individual chunk WAV file (debug mode)."""
    if _job_owners.get(job_id) != username:
        raise HTTPException(404, "Job not found")
    chunks_dir = get_chunks_dir()
    chunk_path = chunks_dir / f"{job_id}_chunk_{chunk_idx:04d}.wav"
    if not chunk_path.exists():
        raise HTTPException(404, "Chunk file not found")

    return FileResponse(
        chunk_path,
        media_type="audio/wav",
        filename=f"chunk_{chunk_idx}.wav",
    )


@router.delete("/job/{job_id}")
async def cleanup_job(job_id: str, username: str = Depends(require_access_key)):
    """Clean up job files and remove from tracking."""
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if _job_owners.get(job_id) != username:
        raise HTTPException(404, "Job not found")

    # Clean output file
    if job.output_file:
        Path(job.output_file).unlink(missing_ok=True)

    # Clean WAV master
    if job.wav_file:
        Path(job.wav_file).unlink(missing_ok=True)

    # Clean chunk files (merged WAV or MP3, if any)
    chunks_dir = get_chunks_dir()
    (chunks_dir / f"{job_id}.wav").unlink(missing_ok=True)
    (chunks_dir / f"{job_id}.mp3").unlink(missing_ok=True)

    del _jobs[job_id]
    _job_owners.pop(job_id, None)
    return {"detail": "Cleaned up"}


# ── Background generation task ──────────────────────────────────

async def _run_generation(job_id: str, req: TTSRequest, username: str, reservation_id: str):
    job = _jobs[job_id]
    quota_settled = False
    try:
        job.status = "processing"

        # Chunk the text
        chunks = chunk_text(req.text, max_chars=req.chunk_size)
        job.chunks_total = len(chunks)

        if not chunks:
            release_tokens(username, reservation_id)
            job.status = "error"
            job.error = "No text to process after chunking"
            return

        chunks_dir = get_chunks_dir()
        output_dir = get_output_dir()

        # Progress callback
        async def on_progress(done: int, total: int, chunk_idx: int):
            job.chunks_done = done
            job.current_chunk = chunk_idx

        # Synthesize all chunks via the selected provider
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

        # Store WAV master path before conversion (so save-audio can serve it)
        if wav_path.suffix == ".wav":
            job.wav_file = str(wav_path)

        # Mix background music only when the user opted in
        if req.bg_enabled and wav_path.suffix == ".wav":
            # Resolve background file: custom upload takes priority over default
            bg_path: Path | None = None
            if req.bg_file_id:
                if Path(req.bg_file_id).name != req.bg_file_id or chr(92) in req.bg_file_id:
                    raise HTTPException(400, "Invalid background file ID")
                candidate = get_bg_uploads_dir() / username / req.bg_file_id
                if candidate.exists():
                    bg_path = candidate
                else:
                    logger.warning(f"Uploaded bg file not found: {req.bg_file_id}; falling back to default")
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
                    job.status = "done"
                    job.output_file = str(output_path)
                    job.bg_mixed = True
                    job.chunks_done = job.chunks_total
                    settle_tokens(username, reservation_id, total_tokens)
                    quota_settled = True
                    increment_counters(username, narrations=1)
                    logger.info(f"Job {job_id} complete (bg mix): {output_path}")
                    return
                # mix failed → fall through to plain conversion below
            else:
                logger.warning("bg_enabled=True but no background file found; skipping mix.")

        # Convert WAV → MP3; keep the WAV master alive for optional download
        job.status = "merging"
        output_path = output_dir / f"narration_{job_id}.mp3"
        if wav_path.suffix == ".mp3":
            # Already MP3, just move it
            wav_path.rename(output_path)
        else:
            await convert_wav_to_mp3(wav_path, output_path, keep_wav=True)

        job.status = "done"
        job.output_file = str(output_path)
        job.chunks_done = job.chunks_total
        settle_tokens(username, reservation_id, total_tokens)
        quota_settled = True
        increment_counters(username, narrations=1)
        logger.info(f"Job {job_id} complete: {output_path} ({total_tokens} tokens used)")

    except asyncio.CancelledError:
        if not quota_settled:
            release_tokens(username, reservation_id)
        logger.info(f"Job {job_id} was aborted")
        job.status = "aborted"
        job.error = "Aborted by user"
    except Exception as e:
        if not quota_settled:
            release_tokens(username, reservation_id)
        logger.exception(f"Job {job_id} failed")
        job.status = "error"
        job.error = str(e)


# ── Video Generation Routes ────────────────────────────────────

@router.post("/video/generate", response_model=VideoJobStatus)
async def generate_video_from_image(
    file: UploadFile = File(...),
    job_id: str = Form(default=""),
    library_filename: str = Form(default=""),
    audio_file: UploadFile = File(default=None),
    username: str = Depends(require_access_key)
):
    """Upload an image and generate a video with audio from either a TTS job, library, or direct upload."""
    enforce_rate_limit(username, "video_generation", limit=2, window_seconds=60)
    # Determine which audio source to use
    audio_path = None
    _temp_audio_path: Path | None = None

    if audio_file and audio_file.filename:
        # Use directly uploaded audio file
        allowed_audio_exts = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac"}
        audio_suffix = Path(audio_file.filename).suffix.lower()
        if audio_suffix not in allowed_audio_exts:
            raise HTTPException(400, f"Unsupported audio type '{audio_suffix}'. Allowed: {', '.join(sorted(allowed_audio_exts))}")
        audio_data = await audio_file.read(100 * 1024 * 1024 + 1)
        if len(audio_data) > 100 * 1024 * 1024:  # 100 MB cap
            raise HTTPException(413, "Audio file too large (max 100 MB)")
        _temp_audio_path = get_output_dir() / f"video_audio_{uuid.uuid4()}{audio_suffix}"
        _temp_audio_path.write_bytes(audio_data)
        audio_path = _temp_audio_path
        logger.info(f"Saved uploaded audio for video: {_temp_audio_path.name} ({len(audio_data)} bytes)")
    elif library_filename:
        # Use library audio file
        from app.utils.helpers import get_audio_output_dir
        if Path(library_filename).name != library_filename or "\\" in library_filename:
            raise HTTPException(404, "Library audio file not found")
        audio_path = get_audio_output_dir() / username / library_filename
        if not audio_path.exists():
            raise HTTPException(404, "Library audio file not found")
    elif job_id:
        # Use TTS job audio
        tts_job = _jobs.get(job_id)
        if not tts_job or _job_owners.get(job_id) != username:
            raise HTTPException(404, "TTS job not found")

        if tts_job.status != "done":
            raise HTTPException(400, f"TTS job must be complete. Status: {tts_job.status}")

        if not tts_job.output_file:
            raise HTTPException(400, "TTS job has no output audio")
        
        audio_path = Path(tts_job.output_file)
    else:
        raise HTTPException(400, "Either job_id, library_filename, or audio_file parameter required")

    # Validate image
    if not file.filename:
        raise HTTPException(400, "Invalid filename")

    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(400, f"Invalid image type: {file.content_type}")

    try:
        # Read and validate image
        image_data = await file.read(20 * 1024 * 1024 + 1)
        if len(image_data) > 20 * 1024 * 1024:
            raise HTTPException(413, "Image too large (max 20 MB)")
        img = Image.open(__import__("io").BytesIO(image_data))
        if img.format not in ("PNG", "JPEG", "WEBP"):
            raise HTTPException(400, "Only PNG, JPEG, and WebP images are supported")
        if img.width * img.height > 25_000_000:
            raise HTTPException(413, "Image dimensions are too large")
        img.verify()
        img = Image.open(__import__("io").BytesIO(image_data))  # reopen after verify
        img.load()
        
        # Save image temporarily
        ext = ".png" if file.filename.endswith(".png") else ".jpg"
        image_path = get_output_dir() / f"video_img_{uuid.uuid4()}{ext}"
        image_path.write_bytes(image_data)
        logger.info(f"Saved temp image: {image_path}")

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Image validation failed: {e}")
        raise HTTPException(400, f"Invalid image: {str(e)}")

    # Consume one lifetime video-generation allowance only after inputs are valid.
    # Count accepted requests, including jobs that may fail during FFmpeg encoding.
    try:
        reserve_video_generation(username)
    except HTTPException:
        image_path.unlink(missing_ok=True)
        if _temp_audio_path:
            _temp_audio_path.unlink(missing_ok=True)
        raise

    # Create video job
    video_job_id = str(uuid.uuid4())[:12]
    video_job = VideoJobStatus(job_id=video_job_id, status="pending")
    _video_jobs[video_job_id] = video_job
    _video_job_owners[video_job_id] = username

    # Start async video generation task
    task = asyncio.create_task(_run_video_generation(
        video_job_id=video_job_id,
        image_path=image_path,
        audio_path=audio_path,
        username=username,
    ))
    _video_tasks[video_job_id] = task

    return video_job


@router.get("/video/status/{video_job_id}", response_model=VideoJobStatus)
async def get_video_status(video_job_id: str, username: str = Depends(require_access_key)):
    """Get video generation job status."""
    job = _video_jobs.get(video_job_id)
    if not job or _video_job_owners.get(video_job_id) != username:
        raise HTTPException(404, "Video job not found")
    return job


@router.get("/video/download/{video_job_id}")
async def download_video(video_job_id: str, username: str = Depends(require_access_key)):
    """Download generated video file."""
    job = _video_jobs.get(video_job_id)
    if not job or _video_job_owners.get(video_job_id) != username:
        raise HTTPException(404, "Video job not found")

    if job.status != "done":
        raise HTTPException(400, f"Video not ready. Status: {job.status}")

    if not job.output_file:
        raise HTTPException(400, "No output video file")

    video_path = Path(job.output_file)
    if not video_path.exists():
        raise HTTPException(404, "Video file not found on disk")

    return FileResponse(
        video_path,
        media_type="video/mp4",
        filename="narration_video.mp4"
    )


async def _run_video_generation(
    video_job_id: str,
    image_path: Path,
    audio_path: Path,
    username: str,
):
    """Background task to generate video from image + audio."""
    job = _video_jobs[video_job_id]
    try:
        logger.info(f"[{video_job_id}] Starting video generation")

        if not image_path.exists():
            raise FileNotFoundError(f"Image not found: {image_path}")
        if not audio_path.exists():
            raise FileNotFoundError(f"Audio not found: {audio_path}")

        # Get audio duration for progress estimation
        audio_duration = None
        try:
            import json as _json
            loop = asyncio.get_event_loop()
            probe_result = await loop.run_in_executor(None, lambda: subprocess.run(
                ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", str(audio_path)],
                capture_output=True, timeout=30
            ))
            info = _json.loads(probe_result.stdout.decode())
            for stream in info.get("streams", []):
                if stream.get("duration"):
                    audio_duration = float(stream["duration"])
                    break
        except Exception as e:
            logger.warning(f"[{video_job_id}] Could not probe audio duration: {e}")

        logger.info(f"[{video_job_id}] Audio duration: {audio_duration}s, image={image_path.name}")

        job.status = "processing"
        job.progress_pct = 5

        output_path = get_video_output_dir() / f"video_{video_job_id}.mp4"

        # Kick off encoding and also update progress while waiting
        encode_task = asyncio.create_task(generate_video(
            image_path=image_path,
            audio_path=audio_path,
            output_mp4=output_path,
        ))

        # Update progress every 2s while encoding runs
        elapsed = 0
        while not encode_task.done():
            await asyncio.sleep(2)
            elapsed += 2
            if audio_duration and audio_duration > 0:
                # crude linear estimate: encoding ~10x real-time with ultrafast
                estimated_total = audio_duration / 10
                pct = min(90, int(elapsed / estimated_total * 100))
            else:
                pct = min(90, 5 + elapsed)
            job.progress_pct = max(job.progress_pct, pct)
            logger.info(f"[{video_job_id}] Encoding... {job.progress_pct}% ({elapsed}s elapsed)")

        result = encode_task.result()
        logger.info(f"[{video_job_id}] generate_video returned: {result}")

        if result:
            job.status = "done"
            job.output_file = str(output_path)
            job.progress_pct = 100
            logger.info(f"[{video_job_id}] Done: {output_path}")
            image_path.unlink(missing_ok=True)
        else:
            job.status = "error"
            job.error = "FFmpeg video generation failed — check server logs"
            logger.error(f"[{video_job_id}] generate_video returned None")

    except FileNotFoundError as e:
        logger.error(f"[{video_job_id}] File error: {e}")
        job.status = "error"
        job.error = str(e)
    except Exception as e:
        logger.exception(f"[{video_job_id}] Video job failed")
        job.status = "error"
        job.error = str(e)
    finally:
        image_path.unlink(missing_ok=True)
        if audio_path.name.startswith("video_audio_"):
            audio_path.unlink(missing_ok=True)

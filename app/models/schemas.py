from __future__ import annotations
from pydantic import BaseModel, Field


class StoryRequest(BaseModel):
    genre: str = Field(default="horror")
    language: str = Field(default="english")
    length: str = Field(default="short", pattern=r"^(short|medium|long)$")
    custom_prompt: str = Field(default="", max_length=2000)


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=500_000)
    voice_name: str = Field(default="Algenib", max_length=100)
    provider: str = Field(default="gemini", pattern=r"^(gemini|chirp|wavenet)$")
    model: str = Field(default="gemini-3.1-flash-tts-preview", max_length=100)
    language_code: str = Field(default="en-US", max_length=32)
    style_instructions: str = Field(default="", max_length=5000)
    accent: str = Field(default="", max_length=200)
    speed: float = Field(default=1.0, ge=0.25, le=2.0)
    pitch: float = Field(default=0.0, ge=-20.0, le=20.0)
    chunk_size: int = Field(default=1500, ge=300, le=5000)
    concurrency: int = Field(default=3, ge=1, le=20)
    # Background music
    bg_enabled: bool = Field(default=False)
    bg_intensity: str = Field(default="low", pattern=r"^(low|medium|high)$")
    bg_ducking: bool = Field(default=False)
    bg_file_id: str | None = Field(default=None, max_length=128)  # ID from /api/upload-bg


class ChunkPreview(BaseModel):
    total_chunks: int
    chunk_sizes: list[int]
    estimated_duration_secs: float


class JobStatus(BaseModel):
    job_id: str
    status: str  # "pending" | "processing" | "merging" | "done" | "error"
    chunks_total: int = 0
    chunks_done: int = 0
    current_chunk: int = -1
    error: str | None = None
    output_file: str | None = None
    wav_file: str | None = None  # path to WAV master while job is alive
    bg_mixed: bool = False       # True when background music was successfully applied


# ── Library models ──────────────────────────────────────────────

class AudioFile(BaseModel):
    id: str
    filename: str          # basename inside output/audio/
    format: str            # "mp3" or "wav"
    voice: str
    provider: str
    model: str
    speed: float
    size_bytes: int
    created_at: str        # ISO datetime string


class LibraryStory(BaseModel):
    id: str
    title: str
    genre: str
    language: str
    text: str
    created_at: str        # ISO datetime string
    audio_files: list[AudioFile] = []


class SaveStoryRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    genre: str = Field(default="")
    language: str = Field(default="")
    text: str = Field(..., min_length=1)


class SaveAudioRequest(BaseModel):
    format: str = Field(..., pattern=r"^(mp3|wav)$")
    voice: str = Field(default="")
    provider: str = Field(default="gemini")
    model: str = Field(default="")
    speed: float = Field(default=1.0)


class AttachAudioRequest(BaseModel):
    story_id: str
    audio_file_id: str


class LibraryGenerateRequest(BaseModel):
    """Start new TTS generation for a library story and attach the result."""
    voice_name: str = Field(default="Algenib", max_length=100)
    provider: str = Field(default="gemini", pattern=r"^(gemini|chirp|wavenet)$")
    model: str = Field(default="gemini-3.1-flash-tts-preview", max_length=100)
    language_code: str = Field(default="en-US", max_length=32)
    style_instructions: str = Field(default="", max_length=5000)
    accent: str = Field(default="", max_length=200)
    speed: float = Field(default=1.0, ge=0.25, le=2.0)
    pitch: float = Field(default=0.0, ge=-20.0, le=20.0)
    chunk_size: int = Field(default=1500, ge=300, le=5000)
    concurrency: int = Field(default=3, ge=1, le=20)
    # Background music
    bg_enabled: bool = Field(default=False)
    bg_intensity: str = Field(default="low", pattern=r"^(low|medium|high)$")
    bg_ducking: bool = Field(default=False)
    bg_file_id: str | None = Field(default=None, max_length=128)  # ID from /api/upload-bg


# ── Video generation models ────────────────────────────────────

class VideoGenerateRequest(BaseModel):
    """Request to generate video from image + job audio."""
    job_id: str  # The TTS job that generated the audio


class VideoJobStatus(BaseModel):
    """Status of video generation job."""
    job_id: str
    status: str  # "pending" | "processing" | "done" | "error"
    error: str | None = None
    output_file: str | None = None  # path to MP4 if done
    progress_pct: int = 0  # 0-100


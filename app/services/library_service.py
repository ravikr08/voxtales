"""
Library service — CRUD for saved stories and their audio files.
Persists to data/library.json; uses an asyncio.Lock for safe concurrent writes.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.models.schemas import AudioFile, LibraryStory, SaveStoryRequest
from app.utils.helpers import get_library_path, get_audio_output_dir

_lock = asyncio.Lock()


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── Disk I/O (always called inside _lock) ──────────────────────

def _read_raw() -> dict:
    path = get_library_path()
    if not path.exists():
        return {"stories": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"stories": []}


def _write_raw(data: dict) -> None:
    get_library_path().write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


# ── Public API ─────────────────────────────────────────────────

async def get_all_stories() -> list[LibraryStory]:
    async with _lock:
        raw = _read_raw()
    return [LibraryStory(**s) for s in raw.get("stories", [])]


async def get_story(story_id: str) -> LibraryStory | None:
    async with _lock:
        raw = _read_raw()
    for s in raw.get("stories", []):
        if s["id"] == story_id:
            return LibraryStory(**s)
    return None


async def create_story(req: SaveStoryRequest) -> LibraryStory:
    story = LibraryStory(
        id=uuid.uuid4().hex[:16],
        title=req.title,
        genre=req.genre,
        language=req.language,
        text=req.text,
        created_at=_now_iso(),
        audio_files=[],
    )
    async with _lock:
        raw = _read_raw()
        raw["stories"].append(story.model_dump())
        _write_raw(raw)
    return story


async def delete_story(story_id: str) -> LibraryStory | None:
    """Delete story and return it (so caller can clean up audio files)."""
    async with _lock:
        raw = _read_raw()
        stories = raw.get("stories", [])
        target = next((s for s in stories if s["id"] == story_id), None)
        if target is None:
            return None
        raw["stories"] = [s for s in stories if s["id"] != story_id]
        _write_raw(raw)
    return LibraryStory(**target)


async def add_audio_to_story(story_id: str, audio: AudioFile) -> LibraryStory | None:
    async with _lock:
        raw = _read_raw()
        for s in raw["stories"]:
            if s["id"] == story_id:
                s.setdefault("audio_files", []).append(audio.model_dump())
                _write_raw(raw)
                return LibraryStory(**s)
    return None


async def remove_audio_from_story(story_id: str, audio_id: str) -> tuple[LibraryStory | None, AudioFile | None]:
    """Remove audio entry; returns (updated_story, removed_audio) or (None, None)."""
    async with _lock:
        raw = _read_raw()
        for s in raw["stories"]:
            if s["id"] == story_id:
                files = s.get("audio_files", [])
                removed = next((a for a in files if a["id"] == audio_id), None)
                if removed is None:
                    return LibraryStory(**s), None
                s["audio_files"] = [a for a in files if a["id"] != audio_id]
                _write_raw(raw)
                return LibraryStory(**s), AudioFile(**removed)
    return None, None


def build_audio_filename(voice: str, provider: str, fmt: str) -> str:
    """Build a datetime-stamped filename for an audio export."""
    ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    safe_voice = voice.replace(" ", "_")[:32]
    safe_provider = provider.replace(" ", "_")[:16]
    return f"{ts}_{safe_voice}_{safe_provider}.{fmt}"


async def save_audio_file(
    source_path: Path,
    voice: str,
    provider: str,
    model: str,
    speed: float,
    fmt: str,
) -> AudioFile:
    """Copy source_path into output/audio/ with a dated name; return AudioFile entry."""
    import shutil

    filename = build_audio_filename(voice, provider, fmt)
    dest = get_audio_output_dir() / filename
    await asyncio.to_thread(shutil.copy2, str(source_path), str(dest))
    size = dest.stat().st_size
    return AudioFile(
        id=uuid.uuid4().hex[:16],
        filename=filename,
        format=fmt,
        voice=voice,
        provider=provider,
        model=model,
        speed=speed,
        size_bytes=size,
        created_at=_now_iso(),
    )

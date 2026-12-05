"""Per-user Firestore library; audio files remain on local output storage."""
from __future__ import annotations
import asyncio
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from app.models.schemas import AudioFile, LibraryStory, SaveStoryRequest
from app.services.firebase_service import get_db
from app.utils.helpers import get_audio_output_dir


def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stories(uid: str):
    return get_db().collection("users").document(uid).collection("stories")


async def get_all_stories(uid: str):
    docs = await asyncio.to_thread(lambda: list(_stories(uid).stream()))
    return [LibraryStory(**(doc.to_dict() or {})) for doc in docs]


async def get_story(uid: str, story_id: str):
    snap = await asyncio.to_thread(lambda: _stories(uid).document(story_id).get())
    return LibraryStory(**snap.to_dict()) if snap.exists else None


async def create_story(uid: str, req: SaveStoryRequest):
    story = LibraryStory(id=uuid.uuid4().hex[:16], title=req.title, genre=req.genre,
        language=req.language, text=req.text, created_at=_now_iso(), audio_files=[])
    await asyncio.to_thread(lambda: _stories(uid).document(story.id).set(story.model_dump()))
    return story


async def delete_story(uid: str, story_id: str):
    story = await get_story(uid, story_id)
    if story:
        await asyncio.to_thread(lambda: _stories(uid).document(story_id).delete())
    return story


async def add_audio_to_story(uid: str, story_id: str, audio: AudioFile):
    ref = _stories(uid).document(story_id)
    def update():
        snap = ref.get()
        if not snap.exists:
            return None
        data = snap.to_dict() or {}
        data.setdefault("audio_files", []).append(audio.model_dump())
        ref.set(data)
        return data
    data = await asyncio.to_thread(update)
    return LibraryStory(**data) if data else None


async def remove_audio_from_story(uid: str, story_id: str, audio_id: str):
    ref = _stories(uid).document(story_id)
    def update():
        snap = ref.get()
        if not snap.exists:
            return None, None
        data = snap.to_dict() or {}
        files = data.get("audio_files", [])
        removed = next((item for item in files if item.get("id") == audio_id), None)
        if removed:
            data["audio_files"] = [item for item in files if item.get("id") != audio_id]
            ref.set(data)
        return data, removed
    data, removed = await asyncio.to_thread(update)
    if not data:
        return None, None
    return LibraryStory(**data), AudioFile(**removed) if removed else None


def build_audio_filename(voice: str, provider: str, fmt: str):
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
    safe_voice = "".join(c if c.isalnum() or c in "-_" else "_" for c in voice)[:32]
    safe_provider = "".join(c if c.isalnum() or c in "-_" else "_" for c in provider)[:16]
    return f"{stamp}_{safe_voice}_{safe_provider}.{fmt}"


async def save_audio_file(source_path: Path, voice: str, provider: str, model: str,
                          speed: float, fmt: str, uid: str):
    filename = build_audio_filename(voice, provider, fmt)
    user_dir = get_audio_output_dir() / uid
    user_dir.mkdir(parents=True, exist_ok=True)
    dest = user_dir / filename
    await asyncio.to_thread(shutil.copy2, str(source_path), str(dest))
    return AudioFile(id=uuid.uuid4().hex[:16], filename=filename, format=fmt,
        voice=voice, provider=provider, model=model, speed=speed,
        size_bytes=dest.stat().st_size, created_at=_now_iso())

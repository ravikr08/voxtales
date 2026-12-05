"""Firestore-backed per-user usage counters and immutable usage logs."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from firebase_admin import firestore

from app.services.firebase_service import get_db

TOKEN_LIMIT = 10_000


def get_user_stats(uid: str) -> dict:
    snap = get_db().collection("users").document(uid).get()
    if not snap.exists:
        raise HTTPException(status_code=404, detail="User profile not found")

    data = snap.to_dict() or {}
    tokens_used = int(data.get("tokens_used", 0))
    return {
        "uid": uid,
        "email": data.get("email", ""),
        "username": data.get("display_name") or data.get("email", ""),
        "tokens_used": tokens_used,
        "tokens_limit": TOKEN_LIMIT,
        "tokens_remaining": max(0, TOKEN_LIMIT - tokens_used),
        "total_story_tokens": int(data.get("totalStoryTokens", 0)),
        "total_audio_tokens": int(data.get("totalAudioTokens", 0)),
        "stories_generated": int(data.get("stories_generated", 0)),
        "narrations_generated": int(data.get("narrations_generated", 0)),
    }


def add_tokens(
    uid: str,
    tokens: int,
    *,
    usage_type: str = "audio",
    model: str | None = None,
) -> int:
    """Atomically add usage and append a per-user log entry.

    Story usage comes from Gemini response usage metadata. Audio usage uses the
    existing TTS provider token-equivalent count returned by synthesize_chunks.
    """
    tokens = int(tokens)
    if tokens <= 0:
        return 0
    if usage_type not in {"story", "audio"}:
        raise ValueError("usage_type must be 'story' or 'audio'")

    db = get_db()
    user_ref = db.collection("users").document(uid)
    log_ref = user_ref.collection("logs").document(uuid.uuid4().hex)
    now = datetime.now(timezone.utc)

    updates = {
        "tokens_used": firestore.Increment(tokens),
        "updated_at": now.isoformat(),
    }
    total_field = "totalStoryTokens" if usage_type == "story" else "totalAudioTokens"
    updates[total_field] = firestore.Increment(tokens)

    log_data = {
        "userId": uid,
        "type": usage_type,
        "tokens": tokens,
        "createdAt": now,
    }
    if model:
        log_data["model"] = model

    transaction = db.transaction()

    @firestore.transactional
    def _record(txn):
        user_snap = user_ref.get(transaction=txn)
        if not user_snap.exists:
            raise HTTPException(status_code=404, detail="User profile not found")
        txn.update(user_ref, updates)
        txn.create(log_ref, log_data)

    _record(transaction)
    return tokens


def _increment_counter(uid: str, field: str) -> None:
    get_db().collection("users").document(uid).update(
        {
            field: firestore.Increment(1),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    )


def increment_stories(uid: str) -> None:
    _increment_counter(uid, "stories_generated")


def increment_narrations(uid: str) -> None:
    _increment_counter(uid, "narrations_generated")

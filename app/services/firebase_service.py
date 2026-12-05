"""Firebase Admin integration using Application Default Credentials."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from functools import lru_cache

import firebase_admin
from firebase_admin import auth, credentials, firestore
from fastapi import HTTPException

PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "gen-lang-client-0767140209")
DATABASE_ID = os.getenv("FIRESTORE_DATABASE_ID", "voxtales")
DEFAULT_QUOTAS = {"tokens_limit": 100000, "stories_limit": 100, "narrations_limit": 100}


@lru_cache(maxsize=1)
def get_firebase_app():
    try:
        return firebase_admin.get_app()
    except ValueError:
        return firebase_admin.initialize_app(
            credentials.ApplicationDefault(), {"projectId": PROJECT_ID}
        )


@lru_cache(maxsize=1)
def get_db():
    return firestore.client(app=get_firebase_app(), database_id=DATABASE_ID)


def verify_id_token(token: str) -> dict:
    try:
        decoded = auth.verify_id_token(token, app=get_firebase_app(), check_revoked=True)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired Firebase session")
    if not decoded.get("email_verified"):
        raise HTTPException(status_code=403, detail="Verify your email address before continuing")
    return decoded


def ensure_user(decoded: dict) -> dict:
    uid = decoded["uid"]
    ref = get_db().collection("users").document(uid)
    now = datetime.now(timezone.utc).isoformat()
    snap = ref.get()
    if not snap.exists:
        data = {
            "uid": uid, "email": decoded.get("email", ""),
            "display_name": decoded.get("name") or "", "email_verified": True,
            "tokens_used": 0, "stories_generated": 0, "narrations_generated": 0,
            **DEFAULT_QUOTAS, "created_at": now, "updated_at": now,
        }
        ref.set(data)
        return data
    data = snap.to_dict() or {}
    updates = {
        "email": decoded.get("email", data.get("email", "")),
        "display_name": decoded.get("name") or data.get("display_name", ""),
        "email_verified": True, "updated_at": now,
    }
    ref.set(updates, merge=True)
    return {**data, **updates}


def get_user_stats(uid: str) -> dict:
    snap = get_db().collection("users").document(uid).get()
    if not snap.exists:
        raise HTTPException(status_code=404, detail="User profile not found")
    data = snap.to_dict() or {}
    return {
        "uid": uid, "email": data.get("email", ""),
        "username": data.get("display_name") or data.get("email", ""),
        "tokens_used": int(data.get("tokens_used", 0)),
        "stories_generated": int(data.get("stories_generated", 0)),
        "narrations_generated": int(data.get("narrations_generated", 0)),
        "tokens_limit": int(data.get("tokens_limit", DEFAULT_QUOTAS["tokens_limit"])),
        "stories_limit": int(data.get("stories_limit", DEFAULT_QUOTAS["stories_limit"])),
        "narrations_limit": int(data.get("narrations_limit", DEFAULT_QUOTAS["narrations_limit"])),
    }


def increment_usage(uid: str, *, tokens: int = 0, stories: int = 0, narrations: int = 0):
    updates = {"updated_at": datetime.now(timezone.utc).isoformat()}
    if tokens > 0:
        updates["tokens_used"] = firestore.Increment(tokens)
    if stories > 0:
        updates["stories_generated"] = firestore.Increment(stories)
    if narrations > 0:
        updates["narrations_generated"] = firestore.Increment(narrations)
    get_db().collection("users").document(uid).set(updates, merge=True)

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
TOKEN_LIMIT = 2000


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
            "tokens_used": 0, "tokens_reserved": 0, "stories_generated": 0, "narrations_generated": 0,
            "created_at": now, "updated_at": now,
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
        "tokens_limit": TOKEN_LIMIT,
        "tokens_remaining": max(0, TOKEN_LIMIT - int(data.get("tokens_used", 0)) - int(data.get("tokens_reserved", 0))),
        "stories_generated": int(data.get("stories_generated", 0)),
        "narrations_generated": int(data.get("narrations_generated", 0)),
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



def reserve_tokens(uid: str, amount: int) -> int:
    """Atomically reserve quota before starting a billable generation."""
    amount = max(0, int(amount))
    if amount == 0:
        return 0
    ref = get_db().collection("users").document(uid)
    transaction = get_db().transaction()

    @firestore.transactional
    def _reserve(txn):
        snap = ref.get(transaction=txn)
        data = snap.to_dict() or {}
        used = int(data.get("tokens_used", 0))
        reserved = int(data.get("tokens_reserved", 0))
        if used + reserved + amount > TOKEN_LIMIT:
            raise HTTPException(status_code=429, detail={
                "message": "Usage limit reached",
                "tokens_used": used,
                "tokens_limit": TOKEN_LIMIT,
                "tokens_remaining": max(0, TOKEN_LIMIT - used - reserved),
            })
        txn.set(ref, {
            "tokens_reserved": firestore.Increment(amount),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }, merge=True)
        return amount

    return _reserve(transaction)


def settle_tokens(uid: str, reserved: int, actual: int):
    """Release a reservation and charge final usage."""
    reserved = max(0, int(reserved))
    actual = max(0, int(actual))
    ref = get_db().collection("users").document(uid)
    transaction = get_db().transaction()

    @firestore.transactional
    def _settle(txn):
        snap = ref.get(transaction=txn)
        data = snap.to_dict() or {}
        used = int(data.get("tokens_used", 0))
        current_reserved = int(data.get("tokens_reserved", 0))
        charge = min(actual, reserved, max(0, TOKEN_LIMIT - used))
        txn.set(ref, {
            "tokens_used": firestore.Increment(charge),
            "tokens_reserved": firestore.Increment(-min(reserved, current_reserved)),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }, merge=True)
        return charge

    return _settle(transaction)


def release_tokens(uid: str, reserved: int):
    """Release quota when generation fails or is cancelled."""
    reserved = max(0, int(reserved))
    if not reserved:
        return
    ref = get_db().collection("users").document(uid)
    transaction = get_db().transaction()

    @firestore.transactional
    def _release(txn):
        snap = ref.get(transaction=txn)
        current = int((snap.to_dict() or {}).get("tokens_reserved", 0))
        if current:
            txn.set(ref, {
                "tokens_reserved": firestore.Increment(-min(reserved, current)),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }, merge=True)

    _release(transaction)

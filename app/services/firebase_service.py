"""Firebase Admin integration using Application Default Credentials."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import uuid

import firebase_admin
from firebase_admin import auth, credentials, firestore
from fastapi import HTTPException

PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "gen-lang-client-0767140209")
DATABASE_ID = os.getenv("FIRESTORE_DATABASE_ID", "voxtales")
TOKEN_LIMIT = 1500
VIDEO_GENERATION_LIMIT = 5
MAX_ACTIVE_GENERATIONS = 3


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
    reap_expired_reservations(uid)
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
        "video_generations_used": int(data.get("video_generations_used", 0)),
        "video_generations_limit": VIDEO_GENERATION_LIMIT,
        "video_generations_remaining": max(0, VIDEO_GENERATION_LIMIT - int(data.get("video_generations_used", 0))),
    }




def enforce_rate_limit(uid: str, action: str, *, limit: int, window_seconds: int):
    """Apply an atomic per-account fixed-window rate limit in Firestore."""
    if limit < 1 or window_seconds < 1:
        raise ValueError("Rate-limit values must be positive")
    now = datetime.now(timezone.utc)
    now_epoch = int(now.timestamp())
    window_start = (now_epoch // window_seconds) * window_seconds
    ref = (
        get_db().collection("users").document(uid)
        .collection("rate_limits").document(action)
    )
    transaction = get_db().transaction()

    @firestore.transactional
    def _check(txn):
        snap = ref.get(transaction=txn)
        data = snap.to_dict() or {}
        if int(data.get("window_start", -1)) == window_start:
            count = int(data.get("count", 0))
            if count >= limit:
                retry_after = max(1, window_seconds - (now_epoch - window_start))
                raise HTTPException(
                    status_code=429,
                    detail=f"Rate limit exceeded for {action}. Try again shortly.",
                    headers={"Retry-After": str(retry_after)},
                )
            count += 1
        else:
            count = 1
        txn.set(ref, {
            "window_start": window_start,
            "count": count,
            "updated_at": now,
        })
        return count

    return _check(transaction)



def reserve_video_generation(uid: str) -> int:
    """Atomically consume one of the account's five lifetime video generations.

    A request is counted once it has passed input validation and is accepted,
    even if the background encoding later fails. The counter is never reset by
    token-quota settlement, job cleanup, or client-provided values.
    """
    db = get_db()
    user_ref = db.collection("users").document(uid)
    transaction = db.transaction()

    @firestore.transactional
    def _reserve(txn):
        snap = user_ref.get(transaction=txn)
        data = snap.to_dict() or {}
        used = int(data.get("video_generations_used", 0))
        if used >= VIDEO_GENERATION_LIMIT:
            raise HTTPException(
                status_code=429,
                detail={
                    "message": "Lifetime video generation limit reached",
                    "video_generations_used": used,
                    "video_generations_limit": VIDEO_GENERATION_LIMIT,
                    "video_generations_remaining": 0,
                },
            )
        updated_used = used + 1
        txn.set(user_ref, {
            "video_generations_used": updated_used,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }, merge=True)
        return updated_used

    return _reserve(transaction)


def increment_counters(uid: str, *, stories: int = 0, narrations: int = 0):
    """Update non-billable counters only; token usage must go through reservations."""
    updates = {"updated_at": datetime.now(timezone.utc).isoformat()}
    if stories > 0:
        updates["stories_generated"] = firestore.Increment(stories)
    if narrations > 0:
        updates["narrations_generated"] = firestore.Increment(narrations)
    get_db().collection("users").document(uid).set(updates, merge=True)



def reap_expired_reservations(uid: str):
    """Release abandoned reservations after a bounded window (e.g. instance crash)."""
    db = get_db()
    user_ref = db.collection("users").document(uid)
    active = user_ref.collection("quota_reservations").where("status", "==", "active").stream()
    now = datetime.now(timezone.utc)

    for candidate in active:
        expires_at = candidate.get("expires_at")
        if not expires_at or expires_at > now:
            continue
        reservation_ref = candidate.reference
        transaction = db.transaction()

        @firestore.transactional
        def _expire(txn):
            user_snap = user_ref.get(transaction=txn)
            reservation_snap = reservation_ref.get(transaction=txn)
            reservation = reservation_snap.to_dict() or {}
            current_expiry = reservation.get("expires_at")
            if reservation.get("status") != "active" or not current_expiry or current_expiry > now:
                return
            amount = int(reservation.get("amount", 0))
            txn.set(user_ref, {
                "tokens_reserved": firestore.Increment(-amount),
                "active_generation_jobs": firestore.Increment(-1),
                "updated_at": now.isoformat(),
            }, merge=True)
            txn.update(reservation_ref, {
                "status": "expired",
                "expired_at": now,
            })

        _expire(transaction)


def reserve_tokens(uid: str, amount: int) -> str:
    """Atomically reserve quota under a unique, single-use reservation ID."""
    reap_expired_reservations(uid)
    amount = max(0, int(amount))
    if amount == 0:
        raise HTTPException(status_code=429, detail="Your 1,500-token allowance has been used.")
    db = get_db()
    user_ref = db.collection("users").document(uid)
    reservation_id = uuid.uuid4().hex
    reservation_ref = user_ref.collection("quota_reservations").document(reservation_id)
    transaction = db.transaction()

    @firestore.transactional
    def _reserve(txn):
        snap = user_ref.get(transaction=txn)
        data = snap.to_dict() or {}
        used = int(data.get("tokens_used", 0))
        reserved = int(data.get("tokens_reserved", 0))
        active_jobs = int(data.get("active_generation_jobs", 0))
        if active_jobs >= MAX_ACTIVE_GENERATIONS:
            raise HTTPException(status_code=429, detail="Too many active generation jobs. Finish or cancel one before starting another.")
        if used + reserved + amount > TOKEN_LIMIT:
            raise HTTPException(status_code=429, detail={
                "message": "Usage limit reached",
                "tokens_used": used,
                "tokens_limit": TOKEN_LIMIT,
                "tokens_remaining": max(0, TOKEN_LIMIT - used - reserved),
            })
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        txn.set(user_ref, {
            "tokens_reserved": firestore.Increment(amount),
            "active_generation_jobs": firestore.Increment(1),
            "updated_at": now,
        }, merge=True)
        txn.create(reservation_ref, {
            "amount": amount,
            "status": "active",
            "created_at": now_dt,
            "expires_at": now_dt + timedelta(hours=2),
        })
        return reservation_id

    return _reserve(transaction)


def settle_tokens(uid: str, reservation_id: str, actual: int) -> int:
    """Settle one active reservation exactly once; never accept client-supplied amounts."""
    actual = max(0, int(actual))
    db = get_db()
    user_ref = db.collection("users").document(uid)
    reservation_ref = user_ref.collection("quota_reservations").document(reservation_id)
    transaction = db.transaction()

    @firestore.transactional
    def _settle(txn):
        user_snap = user_ref.get(transaction=txn)
        reservation_snap = reservation_ref.get(transaction=txn)
        reservation = reservation_snap.to_dict() or {}
        if not reservation_snap.exists or reservation.get("status") != "active":
            raise HTTPException(status_code=409, detail="Usage reservation is no longer active")
        amount = int(reservation.get("amount", 0))
        user_data = user_snap.to_dict() or {}
        used = int(user_data.get("tokens_used", 0))
        charge = min(actual, amount, max(0, TOKEN_LIMIT - used))
        now = datetime.now(timezone.utc).isoformat()
        txn.set(user_ref, {
            "tokens_used": firestore.Increment(charge),
            "tokens_reserved": firestore.Increment(-amount),
            "active_generation_jobs": firestore.Increment(-1),
            "updated_at": now,
        }, merge=True)
        txn.update(reservation_ref, {
            "status": "settled",
            "actual": actual,
            "charged": charge,
            "settled_at": now,
        })
        return charge

    return _settle(transaction)


def release_tokens(uid: str, reservation_id: str):
    """Release one active reservation exactly once."""
    db = get_db()
    user_ref = db.collection("users").document(uid)
    reservation_ref = user_ref.collection("quota_reservations").document(reservation_id)
    transaction = db.transaction()

    @firestore.transactional
    def _release(txn):
        user_snap = user_ref.get(transaction=txn)
        reservation_snap = reservation_ref.get(transaction=txn)
        reservation = reservation_snap.to_dict() or {}
        if not reservation_snap.exists or reservation.get("status") != "active":
            return
        amount = int(reservation.get("amount", 0))
        now = datetime.now(timezone.utc).isoformat()
        txn.set(user_ref, {
            "tokens_reserved": firestore.Increment(-amount),
            "active_generation_jobs": firestore.Increment(-1),
            "updated_at": now,
        }, merge=True)
        txn.update(reservation_ref, {
            "status": "released",
            "released_at": now,
        })

    _release(transaction)

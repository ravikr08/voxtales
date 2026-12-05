"""VoxTales-managed email/password authentication backed by Firestore."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import HTTPException
from firebase_admin import firestore

from app.services.firebase_service import get_db

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "voxtales"
JWT_AUDIENCE = "voxtales-api"
ACCESS_TOKEN_HOURS = 12
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def _secret() -> str:
    value = os.getenv("AUTH_SECRET_KEY", "")
    if len(value) < 32:
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured. Set AUTH_SECRET_KEY to a random secret of at least 32 characters.",
        )
    return value


def _email_key(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=64
    )
    return "scrypt$16384$8$1$" + salt.hex() + "$" + digest.hex()


def _verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, n, r, p, salt_hex, digest_hex = encoded.split("$")
        if algorithm != "scrypt":
            return False
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _issue_token(uid: str, email: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": uid,
        "email": email,
        "iat": now,
        "exp": now + timedelta(hours=ACCESS_TOKEN_HOURS),
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, _secret(), algorithm=JWT_ALGORITHM)


def verify_access_token(token: str) -> dict:
    try:
        return jwt.decode(
            token,
            _secret(),
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={"require": ["sub", "exp", "iat", "jti"]},
        )
    except HTTPException:
        raise
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired session")


def enforce_auth_rate_limit(key: str, *, limit: int, window_seconds: int) -> None:
    now = datetime.now(timezone.utc)
    epoch = int(now.timestamp())
    window_start = (epoch // window_seconds) * window_seconds
    db = get_db()
    ref = db.collection("auth_rate_limits").document(
        hashlib.sha256(key.encode("utf-8")).hexdigest()
    )
    transaction = db.transaction()

    @firestore.transactional
    def _check(txn):
        snap = ref.get(transaction=txn)
        data = snap.to_dict() or {}
        count = (
            int(data.get("count", 0))
            if int(data.get("window_start", -1)) == window_start
            else 0
        )
        if count >= limit:
            retry_after = max(1, window_seconds - (epoch - window_start))
            raise HTTPException(
                status_code=429,
                detail="Too many authentication attempts. Try again later.",
                headers={"Retry-After": str(retry_after)},
            )
        txn.set(
            ref,
            {
                "window_start": window_start,
                "count": count + 1,
                "updated_at": now,
            },
        )

    _check(transaction)


def register_account(email: str, password: str) -> dict:
    _secret()
    normalized = email.strip().lower()
    if len(normalized) > 254 or not EMAIL_RE.fullmatch(normalized):
        raise HTTPException(status_code=400, detail="Enter a valid email address")
    if len(password) < 10 or len(password) > 128:
        raise HTTPException(
            status_code=400,
            detail="Password must be between 10 and 128 characters",
        )

    db = get_db()
    email_ref = db.collection("auth_accounts").document(_email_key(normalized))
    uid = uuid.uuid4().hex
    user_ref = db.collection("users").document(uid)
    now = datetime.now(timezone.utc)
    password_hash = _hash_password(password)
    transaction = db.transaction()

    @firestore.transactional
    def _create(txn):
        if email_ref.get(transaction=txn).exists:
            raise HTTPException(
                status_code=409,
                detail="An account with this email already exists",
            )
        txn.create(
            email_ref,
            {
                "uid": uid,
                "email": normalized,
                "password_hash": password_hash,
                "created_at": now,
                "updated_at": now,
            },
        )
        txn.create(
            user_ref,
            {
                "uid": uid,
                "email": normalized,
                "display_name": normalized,
                "tokens_used": 0,
                "totalStoryTokens": 0,
                "totalAudioTokens": 0,
                "stories_generated": 0,
                "narrations_generated": 0,
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            },
        )

    _create(transaction)
    return {"access_token": _issue_token(uid, normalized), "token_type": "bearer"}


_DUMMY_PASSWORD_HASH = _hash_password(secrets.token_urlsafe(24))


def login_account(email: str, password: str) -> dict:
    _secret()
    normalized = email.strip().lower()
    if not normalized or not password:
        raise HTTPException(status_code=400, detail="Email and password are required")

    snap = get_db().collection("auth_accounts").document(_email_key(normalized)).get()
    account = snap.to_dict() if snap.exists else None
    encoded_hash = account["password_hash"] if account else _DUMMY_PASSWORD_HASH
    valid = _verify_password(password, encoded_hash)

    if not account or not valid:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    return {"access_token": _issue_token(account["uid"], normalized), "token_type": "bearer"}

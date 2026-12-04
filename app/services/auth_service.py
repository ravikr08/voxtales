import hashlib
import json
import secrets
import time
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent.parent / "data"
USERS_FILE = DATA_DIR / "users.json"
SESSION_TTL = 86400 * 7  # 7 days

# In-memory sessions: {token: {"username": str, "expires_at": float}}
_sessions: dict[str, dict] = {}


def _ensure_data_dir():
    DATA_DIR.mkdir(exist_ok=True)


def _hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def _load_users() -> dict:
    _ensure_data_dir()
    if not USERS_FILE.exists():
        users = {
            "admin": {
                "password_hash": _hash_password("admin"),
                "tokens_used": 0,
                "stories_generated": 0,
                "narrations_generated": 0,
                "created_at": time.time(),
            }
        }
        _save_users(users)
        return users
    with open(USERS_FILE, encoding="utf-8") as f:
        return json.load(f)


def _save_users(users: dict):
    _ensure_data_dir()
    with open(USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(users, f, indent=2)


def login(username: str, password: str) -> str | None:
    users = _load_users()
    user = users.get(username)
    if not user:
        return None
    if user["password_hash"] != _hash_password(password):
        return None
    token = secrets.token_urlsafe(32)
    _sessions[token] = {
        "username": username,
        "expires_at": time.time() + SESSION_TTL,
    }
    return token


def logout(token: str):
    _sessions.pop(token, None)


def verify_session(token: str) -> str | None:
    """Returns username if session is valid, else None."""
    session = _sessions.get(token)
    if not session:
        return None
    if time.time() > session["expires_at"]:
        del _sessions[token]
        return None
    return session["username"]


def get_user_stats(username: str) -> dict | None:
    users = _load_users()
    user = users.get(username)
    if not user:
        return None
    return {
        "username": username,
        "tokens_used": user.get("tokens_used", 0),
        "stories_generated": user.get("stories_generated", 0),
        "narrations_generated": user.get("narrations_generated", 0),
    }


def add_tokens(username: str, tokens: int):
    if tokens <= 0:
        return
    users = _load_users()
    if username in users:
        users[username]["tokens_used"] = users[username].get("tokens_used", 0) + tokens
        _save_users(users)


def increment_stories(username: str):
    users = _load_users()
    if username in users:
        users[username]["stories_generated"] = users[username].get("stories_generated", 0) + 1
        _save_users(users)


def increment_narrations(username: str):
    users = _load_users()
    if username in users:
        users[username]["narrations_generated"] = users[username].get("narrations_generated", 0) + 1
        _save_users(users)

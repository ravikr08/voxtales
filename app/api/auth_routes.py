from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel

from app.services.auth_service import login, logout, verify_session, get_user_stats

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    token: str
    username: str
    tokens_used: int
    stories_generated: int
    narrations_generated: int


async def require_auth(authorization: str = Header(None)) -> str:
    """FastAPI dependency — returns username or raises 401."""
    if not authorization:
        raise HTTPException(status_code=401, detail="Authorization header required")
    token = authorization.removeprefix("Bearer ").strip()
    username = verify_session(token)
    if not username:
        raise HTTPException(status_code=401, detail="Session expired or invalid")
    return username


@router.post("/login", response_model=LoginResponse)
async def do_login(req: LoginRequest):
    token = login(req.username, req.password)
    if not token:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    stats = get_user_stats(req.username)
    return LoginResponse(
        token=token,
        username=req.username,
        tokens_used=stats["tokens_used"],
        stories_generated=stats["stories_generated"],
        narrations_generated=stats["narrations_generated"],
    )


@router.post("/logout")
async def do_logout(authorization: str = Header(None)):
    if authorization:
        token = authorization.removeprefix("Bearer ").strip()
        logout(token)
    return {"detail": "Logged out"}


@router.get("/me")
async def get_me(authorization: str = Header(None)):
    if not authorization:
        raise HTTPException(status_code=401, detail="Not authenticated")
    token = authorization.removeprefix("Bearer ").strip()
    username = verify_session(token)
    if not username:
        raise HTTPException(status_code=401, detail="Session expired")
    stats = get_user_stats(username)
    if not stats:
        raise HTTPException(status_code=404, detail="User not found")
    return stats

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.services.auth_service import get_user_stats
from app.services.password_auth import (
    enforce_auth_rate_limit,
    login_account,
    register_account,
    verify_access_token,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


async def require_auth(authorization: str = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer token required")
    claims = verify_access_token(authorization[7:].strip())
    return claims["sub"]


@router.post("/register")
async def register(req: Credentials):
    email = req.email.strip().lower()
    enforce_auth_rate_limit(f"register-email:{email}", limit=3, window_seconds=3600)
    return register_account(email, req.password)


@router.post("/login")
async def login(req: Credentials):
    email = req.email.strip().lower()
    enforce_auth_rate_limit(f"login-email:{email}", limit=10, window_seconds=900)
    return login_account(email, req.password)


@router.get("/me")
async def get_me(uid: str = Depends(require_auth)):
    return get_user_stats(uid)


@router.post("/logout")
async def do_logout(uid: str = Depends(require_auth)):
    return {"detail": "Signed out"}

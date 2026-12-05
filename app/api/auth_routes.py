from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from app.services.firebase_service import get_user_stats
from app.services.password_auth import enforce_auth_rate_limit, login_account, register_account, verify_access_token

router = APIRouter(prefix="/api/auth", tags=["auth"])

class Credentials(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)

async def require_auth(authorization: str = Header(None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer token required")
    return verify_access_token(authorization[7:].strip())["sub"]

def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"

@router.post("/register")
async def register(req: Credentials, request: Request):
    ip = _client_ip(request)
    enforce_auth_rate_limit(f"register-ip:{ip}", limit=5, window_seconds=3600)
    enforce_auth_rate_limit(f"register-email:{req.email.strip().lower()}", limit=3, window_seconds=3600)
    return register_account(req.email, req.password)

@router.post("/login")
async def login(req: Credentials, request: Request):
    ip = _client_ip(request)
    enforce_auth_rate_limit(f"login-ip:{ip}", limit=20, window_seconds=900)
    enforce_auth_rate_limit(f"login-email:{req.email.strip().lower()}", limit=10, window_seconds=900)
    return login_account(req.email, req.password)

@router.get("/me")
async def get_me(uid: str = Depends(require_auth)):
    return get_user_stats(uid)

@router.post("/logout")
async def do_logout(uid: str = Depends(require_auth)):
    return {"detail": "Signed out"}

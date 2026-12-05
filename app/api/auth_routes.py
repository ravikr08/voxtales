from fastapi import APIRouter, Depends, Header, HTTPException

from app.services.firebase_service import verify_id_token, ensure_user, get_user_stats

router = APIRouter(prefix="/api/auth", tags=["auth"])


async def require_auth(authorization: str = Header(None)) -> str:
    """Verify Firebase ID token and return the verified Firebase UID."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Firebase Bearer token required")
    decoded = verify_id_token(authorization[7:].strip())
    ensure_user(decoded)
    return decoded["uid"]


@router.get("/me")
async def get_me(uid: str = Depends(require_auth)):
    return get_user_stats(uid)


@router.post("/logout")
async def do_logout(uid: str = Depends(require_auth)):
    # The Firebase client SDK clears the persisted session.
    return {"detail": "Signed out"}

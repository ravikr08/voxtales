import hmac,os
from fastapi import Header,HTTPException,APIRouter,Depends
from app.services.quota_service import get_user_stats
def require_access_key(authorization:str|None=Header(default=None),x_access_key:str|None=Header(default=None))->str:
 expected=os.getenv("ACCESS_KEY","");supplied=x_access_key or ""
 if not supplied and authorization and authorization.lower().startswith("bearer "):supplied=authorization[7:].strip()
 if not expected:raise HTTPException(503,"ACCESS_KEY is not configured")
 if not supplied or not hmac.compare_digest(supplied,expected):raise HTTPException(401,"Valid access key required")
 return "shared"
router=APIRouter(prefix="/api/access",tags=["access"])
@router.post("/verify")
async def verify(uid:str=Depends(require_access_key)):return get_user_stats(uid)
@router.get("/usage")
async def usage(uid:str=Depends(require_access_key)):return get_user_stats(uid)

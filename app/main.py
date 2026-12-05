import logging
import os
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from app.api.routes import router
from app.api.library_routes import router as library_router
from app.api.auth_routes import router as auth_router
from app.services.quota_service import init_db
from app.services.library_service import init_library_db

load_dotenv()
logging.basicConfig(level=logging.INFO)
app = FastAPI(title="VoxTales — AI Voice Narrator", version="2.0.0")
app.include_router(auth_router)
app.include_router(router)
app.include_router(library_router)
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

@app.on_event("startup")
async def startup():
    init_db()
    init_library_db()

@app.get("/")
async def index():
    return FileResponse(str(STATIC_DIR / "index.html"))

@app.get("/health")
async def health():
    from app.utils.helpers import check_ffmpeg
    return {"status": "ok", "ffmpeg": check_ffmpeg()}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")), reload=True)

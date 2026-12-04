import logging
import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pathlib import Path

from app.api.routes import router
from app.api.auth_routes import router as auth_router
from app.api.library_routes import router as library_router

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)

app = FastAPI(title="Vōx — AI Voice Narrator", version="1.0.0")

app.include_router(auth_router)
app.include_router(router)
app.include_router(library_router)

# Serve static frontend
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/health")
async def health():
    from app.utils.helpers import check_ffmpeg
    return {
        "status": "ok",
        "ffmpeg": check_ffmpeg(),
        "gcp_credentials": bool(os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        reload=True,
    )

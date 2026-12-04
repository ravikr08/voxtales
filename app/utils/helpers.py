import os
import shutil
import subprocess
from pathlib import Path


def get_project_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def get_output_dir() -> Path:
    d = get_project_root() / os.getenv("OUTPUT_DIR", "output")
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_chunks_dir() -> Path:
    d = get_project_root() / os.getenv("CHUNKS_DIR", "chunks")
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_audio_output_dir() -> Path:
    """Return the directory where named audio exports (MP3/WAV) are saved."""
    d = get_project_root() / "output" / "audio"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_video_output_dir() -> Path:
    """Return the directory where generated videos are saved."""
    d = get_project_root() / "output" / "video"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_library_path() -> Path:
    return get_project_root() / "data" / "library.json"


def get_background_music_path() -> Path | None:
    """Return the first MP3 found in the data/ folder, or None if absent."""
    data_dir = get_project_root() / "data"
    for mp3 in sorted(data_dir.glob("*.mp3")):
        return mp3
    return None


def get_bg_uploads_dir() -> Path:
    """Temp directory for user-uploaded background music files."""
    d = get_project_root() / "output" / "bg_uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def check_ffmpeg() -> bool:
    """Check whether ffmpeg is reachable, even if PATH wasn't updated before process start."""
    # 1. Fast check via PATH
    if shutil.which("ffmpeg"):
        return True

    # 2. Probe common Windows install locations (winget, choco, manual)
    candidates = [
        r"C:\ffmpeg\bin\ffmpeg.exe",
        r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
        r"C:\ProgramData\chocolatey\bin\ffmpeg.exe",
    ]
    # Also scan winget package dirs
    winget_base = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    if winget_base.exists():
        for d in winget_base.iterdir():
            if "ffmpeg" in d.name.lower():
                for exe in d.rglob("ffmpeg.exe"):
                    candidates.append(str(exe))

    for path in candidates:
        if Path(path).exists():
            # Add its parent to PATH for this process so subsequent calls work
            os.environ["PATH"] = str(Path(path).parent) + os.pathsep + os.environ.get("PATH", "")
            return True

    # 3. Last resort: try to run it directly
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=5)
        return True
    except Exception:
        return False

# Vōx — AI Voice Narrator

A local web application for generating long-form Text-to-Speech audio using Google Cloud TTS API. Optimized for Hindi and English storytelling narration (10–60 minutes).

## Project Structure

```
├── app/
│   ├── api/
│   │   └── routes.py          # FastAPI endpoints
│   ├── models/
│   │   └── schemas.py         # Pydantic request/response models
│   ├── services/
│   │   ├── chunking.py        # Text chunking logic
│   │   ├── ssml_processor.py  # SSML auto-enhancement
│   │   ├── tts_service.py     # Google Cloud TTS integration
│   │   └── audio_merge.py     # FFmpeg audio merging
│   ├── utils/
│   │   └── helpers.py         # Utility functions
│   └── main.py                # FastAPI app entry point
├── static/
│   └── index.html             # Frontend UI
├── output/                    # Generated final audio (auto-created)
├── chunks/                    # Temporary chunk files (auto-created)
├── requirements.txt
├── .env.example
└── README.md
```

## Prerequisites

### 1. Python 3.11+

### 2. FFmpeg

FFmpeg must be installed and available in your system PATH.

**Windows (winget):**
```bash
winget install FFmpeg
```

**Windows (choco):**
```bash
choco install ffmpeg
```

**macOS:**
```bash
brew install ffmpeg
```

**Linux (Ubuntu/Debian):**
```bash
sudo apt install ffmpeg
```

Verify installation:
```bash
ffmpeg -version
```

### 3. Google Cloud Text-to-Speech API

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a project (or select existing)
3. Enable the **Cloud Text-to-Speech API**
4. Create a **Service Account**:
   - Go to IAM & Admin → Service Accounts
   - Create a new service account
   - Grant the role: `Cloud Text-to-Speech User`
   - Create a JSON key and download it
5. Place the JSON key file somewhere safe (e.g., project root)

## Setup

### 1. Clone / navigate to the project folder

```bash
cd "path/to/New folder"
```

### 2. Create virtual environment

```bash
python -m venv venv
venv\Scripts\activate    # Windows
# source venv/bin/activate  # macOS/Linux
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment

Copy `.env.example` to `.env` and set your credentials path:

```bash
copy .env.example .env
```

Edit `.env`:
```
GOOGLE_APPLICATION_CREDENTIALS=C:\path\to\your-service-account-key.json
```

**Alternative:** If you have `gcloud` CLI installed:
```bash
gcloud auth application-default login
```
This creates default credentials and you can leave `GOOGLE_APPLICATION_CREDENTIALS` blank.

## Running

```bash
python -m app.main
```

Or with uvicorn directly:
```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open **http://127.0.0.1:8000** in your browser.

## How It Works

1. **Input text** in the textarea or upload a `.txt` file
2. **Configure voice settings**: language, voice, speed, pitch, tone preset
3. **Adjust chunk size** if needed (affects API request granularity)
4. Click **Generate Narration**
5. The backend:
   - Splits text into chunks (respecting sentence/paragraph boundaries)
   - Optionally wraps each chunk in SSML with tone-appropriate pauses
   - Calls Google Cloud TTS API for each chunk (5 concurrent requests)
   - Retries failed chunks once automatically
   - Merges all chunks into a single MP3 using FFmpeg
6. **Play or download** the result directly in the browser
7. **Individual chunks** can be downloaded in debug mode

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/` | Serve frontend |
| `GET` | `/health` | Check backend + FFmpeg status |
| `POST` | `/api/preview-chunks` | Preview chunk count & estimated duration |
| `POST` | `/api/generate` | Start TTS generation job |
| `GET` | `/api/status/{job_id}` | Poll job progress |
| `GET` | `/api/download/{job_id}` | Download final merged MP3 |
| `GET` | `/api/download-chunk/{job_id}/{idx}` | Download individual chunk |
| `DELETE` | `/api/job/{job_id}` | Clean up job files |

## Features

- **Long-form support**: Handles 10,000+ words via automatic chunking
- **SSML enhancement**: Auto-inserts pauses, adjusts pacing per tone preset
- **Manual SSML editing**: Toggle to write custom SSML
- **Tone presets**: Normal, Horror (slow + deep), Storytelling (balanced)
- **Real-time progress**: Live chunk completion tracking
- **Async processing**: Non-blocking background generation
- **Retry logic**: Failed chunks are retried once automatically
- **Debug mode**: Download individual chunk audio files
- **Dark theme UI**: Minimal, functional, optimized for long sessions

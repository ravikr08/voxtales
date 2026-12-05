# VoxTales — AI Voice Narrator

Turn long-form text and story ideas into narrated audio with configurable voices, pacing, and tone presets. VoxTales is built for storytelling in Hindi and English, with support for long-form narration.

## Live Demo

**[Open VoxTales](https://voxtales-210694376316.asia-south2.run.app/)**

The application is deployed on Google Cloud Run.

## Features

- **Long-form narration:** Handles 10,000+ words through automatic text chunking that respects sentence and paragraph boundaries.
- **Text-to-speech:** Generates narration using Google Cloud Text-to-Speech.
- **SSML enhancement:** Automatically adds pauses and adjusts pacing based on the selected tone.
- **Manual SSML editing:** Switch to custom SSML when you need more control over pronunciation, pauses, and delivery.
- **Tone presets:** Normal, Horror (slow and deep), and Storytelling (balanced).
- **Voice controls:** Configure language, voice, speaking speed, and pitch.
- **Real-time progress:** Track completed audio chunks while generation runs in the background.
- **Automatic retries:** Failed chunks are retried automatically.
- **Audio output:** Combines generated chunks into a single MP3 using FFmpeg.
- **Debug mode:** Download individual audio chunks for inspection.
- **Minimal dark interface:** Designed for focused, long-form narration sessions.

## Tech Stack

- **Backend:** Python, FastAPI
- **Text-to-speech:** Google Cloud Text-to-Speech
- **AI integration:** Gemini / Vertex AI
- **Audio processing:** FFmpeg
- **Frontend:** HTML, CSS, JavaScript
- **Deployment:** Docker, Google Cloud Run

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

## Run Locally

### Prerequisites

- Python 3.11+
- FFmpeg installed and available in your system PATH
- A Google Cloud project with the Cloud Text-to-Speech API enabled
- Google Cloud credentials with permission to use Text-to-Speech

### 1. Clone the repository

```bash
git clone https://github.com/ravikr08/voxtales.git
cd voxtales
```

### 2. Create and activate a virtual environment

**Windows**
```powershell
python -m venv venv
venv\\Scripts\\activate
```

**macOS / Linux**
```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Install FFmpeg

Install FFmpeg using the package manager for your operating system.

**Windows (winget)**
```powershell
winget install FFmpeg
```

**Windows (Chocolatey)**
```powershell
choco install ffmpeg
```

**macOS**
```bash
brew install ffmpeg
```

**Ubuntu / Debian**
```bash
sudo apt install ffmpeg
```

Verify the installation:

```bash
ffmpeg -version
```

### 5. Configure Google Cloud credentials

1. Open the [Google Cloud Console](https://console.cloud.google.com/).
2. Select or create a Google Cloud project.
3. Enable the **Cloud Text-to-Speech API**.
4. Create a service account and grant the required Text-to-Speech permissions.
5. Create a JSON key and store it securely outside version control.

Copy `.env.example` to `.env` and set the credentials file path:

```env
GOOGLE_APPLICATION_CREDENTIALS=/absolute/path/to/service-account-key.json
```

Alternatively, use Application Default Credentials:

```bash
gcloud auth application-default login
```

Never commit service-account keys, API keys, or other credentials to the repository.

### 6. Start the application

Run with Python:

```bash
python -m app.main
```

Or run with Uvicorn:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.

## How It Works

1. Enter text in the editor or upload a `.txt` file.
2. Configure language, voice, speed, pitch, and tone preset.
3. Adjust the chunk size if required.
4. Start narration generation.
5. VoxTales splits the text into manageable chunks and optionally enhances them with SSML.
6. Chunks are sent to Google Cloud Text-to-Speech asynchronously, with progress updates and automatic retries.
7. FFmpeg merges the generated audio chunks into a single MP3.
8. Play or download the final narration. Individual chunks are available in debug mode.

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Serve the frontend |
| `GET` | `/health` | Check backend and FFmpeg status |
| `POST` | `/api/preview-chunks` | Preview chunk count and estimated duration |
| `POST` | `/api/generate` | Start a narration generation job |
| `GET` | `/api/status/{job_id}` | Get job progress |
| `GET` | `/api/download/{job_id}` | Download the merged MP3 |
| `GET` | `/api/download-chunk/{job_id}/{idx}` | Download an individual audio chunk |
| `DELETE` | `/api/job/{job_id}` | Clean up job files |

## Repository

[View the source code on GitHub](https://github.com/ravikr08/voxtales)

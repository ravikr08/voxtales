# Vōx — AI Voice Narrator

A local web application for generating long-form Text-to-Speech audio using Google Cloud TTS API. Optimized for Hindi and English storytelling narration (10–60 minutes).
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

## Authentication and Firestore

VoxTales manages email/password accounts in the FastAPI backend. Passwords are stored as salted scrypt hashes; authenticated API requests use signed JWT access tokens. Firebase Authentication and Google sign-in are not used.

Firestore remains the application data store for account profiles, usage counters, rate limits, and story libraries. The named database is `voxtales`.

Each new account receives a shared allowance of **1,500 usage units** across story generation and narration, plus **five lifetime video-generation requests**. Existing Firebase Authentication accounts must register again. Their old Firebase-UID-based story libraries and usage records are not automatically migrated.

Set these backend environment variables:

```env
FIREBASE_PROJECT_ID=gen-lang-client-0767140209
FIRESTORE_DATABASE_ID=voxtales
AUTH_SECRET_KEY=<random-secret-at-least-32-characters>
```

Generate the JWT signing secret with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Keep `AUTH_SECRET_KEY` private and stable across all Cloud Run instances. Changing it invalidates existing sessions. Access tokens expire after 12 hours.

### Backend credentials and IAM

- On Cloud Run, use the attached runtime service account and Application Default
  Credentials. Grant that service account the **Cloud Datastore User** role so it
  can access Firestore.
- Locally, use `gcloud auth application-default login` with an identity that has
  Firestore access.
- Do not create or commit a service-account JSON key for Firebase Admin.

Firestore client rules can deny all browser access because the application accesses
Firestore only through Firebase Admin. Admin SDK requests use IAM and bypass
Firestore client security rules.

The repository includes a deny-all `firestore.rules` policy for the named `voxtales`
Firestore database. Deploy it after selecting the correct Firebase project:

```bash
firebase use gen-lang-client-0767140209
firebase deploy --only firestore:rules
```

The browser does not access Firestore directly. The Cloud Run service accesses Firestore through its runtime service account.

### Data and deployment notes

User profiles are stored in `users/{uid}`; stories are stored in
`users/{uid}/stories/{storyId}`. Existing local `data/library.json` content is
not automatically imported. Audio files remain on the Cloud Run filesystem under
per-user directories and can be lost when instances are replaced. Persistent media
storage in Cloud Storage is a separate follow-up.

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

## VoxTales authentication configuration

VoxTales manages email/password accounts in the FastAPI backend. Firebase Authentication is not used. Firestore remains the data store for account profiles, usage counters, and story libraries.

Set `AUTH_SECRET_KEY` in the Cloud Run service environment to a cryptographically random value of at least 32 characters. Generate one with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Keep this value private and stable across all Cloud Run instances. Changing it invalidates all existing VoxTales sessions. Access tokens expire after 12 hours.

New accounts start with a fresh VoxTales profile and allowance. Existing Firebase Authentication accounts must register again; their old Firebase-UID-based story libraries and usage records are not automatically migrated.

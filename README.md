# VoxTales — AI Voice Narrator

Story generation, narration, background music, and video creation.

## Authentication and accounts

VoxTales uses backend-managed email/password authentication. Passwords are stored as salted scrypt hashes in Firestore, and the FastAPI backend issues signed JWT access tokens with a 12-hour lifetime. The browser stores the access token and sends it as a Bearer token to protected API routes. Firestore is accessed only by the backend; browser Firestore access is denied by the security rules.

New accounts are created through `POST /api/auth/register`. Existing local JSON accounts are not migrated automatically.

## Token usage

Each account has a **10,000-token allowance** shared by story generation and narration. The backend records completed generation usage and returns the remaining balance from `GET /api/auth/me`.

- Story usage is taken from Gemini response usage metadata after generation completes.
- Narration usage uses the existing TTS provider token-equivalent count returned by the synthesis pipeline.
- Each usage event is recorded under `users/{uid}/logs`, with its type, token count, model (when available), and timestamp.
- The aggregate `tokens_used` value is updated atomically with the corresponding usage log.

## Firestore and Cloud Run configuration

The backend uses Firebase Admin SDK with Application Default Credentials. On Cloud Run, it uses the attached runtime service account; do not create or commit a service-account JSON key.

Set these environment variables:

```env
FIREBASE_PROJECT_ID=gen-lang-client-0767140209
FIRESTORE_DATABASE_ID=ai-studio-c108685d-d127-43d0-b0ca-2529134aa0f9
AUTH_SECRET_KEY=<random-secret-at-least-32-characters>
```

Generate the JWT signing secret with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Keep `AUTH_SECRET_KEY` private and stable across all Cloud Run instances. Changing it invalidates existing sessions.

The Cloud Run runtime service account must have the **Cloud Datastore User** IAM role (`roles/datastore.user`) on the project. Firestore server SDK requests use IAM and bypass Firestore Security Rules. The browser must not read or write Firestore directly.

## Local setup

Install Python 3.11+ and FFmpeg. Configure `.env` using `.env.example`, install dependencies, then run:

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

For local Firestore access, authenticate with Google Application Default Credentials using an identity that has Firestore access.

## Storage notes

Cloud Run's local filesystem is ephemeral. Generated audio, temporary files, and the current library JSON store may be lost when instances are replaced. Persistent media and library storage are separate from the Firestore token-usage work and are not migrated by it.

## Migration notes

The previous local `data/users.json` accounts and their usage counters are not migrated. Users must register in the configured Firestore database. Existing story-library files remain in the current local storage implementation.

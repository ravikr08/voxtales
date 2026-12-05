# VoxTales — AI Voice Narrator

Story generation, narration, background music, and video creation.

## Access
No user accounts, Firebase Authentication, JWT sessions, or browser Firebase SDK. Visitors enter one shared access key in the right-side panel. The backend validates it against `ACCESS_KEY`; the stored key is never sent to the browser. The submitted key is held in tab-scoped session storage.

All visitors share one PostgreSQL-backed 1,500-token allowance, five lifetime video generations, and at most three concurrent generation jobs. Story generation and narration consume the same token pool.

## Configuration
Set `ACCESS_KEY` and `DATABASE_URL` on Cloud Run. Store `ACCESS_KEY` in Google Secret Manager and grant the Cloud Run runtime service account access. Use managed PostgreSQL for shared quota and story metadata. Never commit secrets. Cloud Run local disk is ephemeral; generated audio may be lost when instances are replaced. Use Cloud Storage for persistent media.

## Local setup
Install Python 3.11+, FFmpeg, and PostgreSQL. Configure `.env`, run `pip install -r requirements.txt`, then `uvicorn app.main:app --reload`.

## Migration
Firebase and Firestore are no longer used. Existing accounts, usage records, and saved stories are not migrated.

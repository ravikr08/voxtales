"""
TTS Provider abstraction layer.

Supports:
  - Gemini TTS (google.cloud.texttospeech SDK, ADC auth, model_name in VoiceSelectionParams)
  - Chirp 3 HD (google.cloud.texttospeech, Application Default Credentials)
  - WaveNet / Neural2 (google.cloud.texttospeech, Application Default Credentials)

All three providers use the google-cloud-texttospeech SDK and ADC credentials.
Gemini TTS passes model_name="gemini-2.5-flash-preview-tts" (or other Gemini models)
"""
from __future__ import annotations

import asyncio
import io
import logging
import wave
from abc import ABC, abstractmethod

logger = logging.getLogger(__name__)


# ── Gemini voice catalogue ──────────────────────────────────────
GEMINI_VOICES = [
    {"name": "Achernar",      "gender": "F", "style": "Soft"},
    {"name": "Achird",        "gender": "M", "style": "Friendly"},
    {"name": "Algenib",       "gender": "M", "style": "Gravelly"},
    {"name": "Algieba",       "gender": "M", "style": "Smooth"},
    {"name": "Alnilam",       "gender": "M", "style": "Firm"},
    {"name": "Aoede",         "gender": "F", "style": "Breezy"},
    {"name": "Autonoe",       "gender": "F", "style": "Bright"},
    {"name": "Callirrhoe",    "gender": "F", "style": "Easy-going"},
    {"name": "Charon",        "gender": "M", "style": "Informative"},
    {"name": "Despina",       "gender": "F", "style": "Smooth"},
    {"name": "Enceladus",     "gender": "M", "style": "Breathy"},
    {"name": "Erinome",       "gender": "F", "style": "Clear"},
    {"name": "Fenrir",        "gender": "M", "style": "Excitable"},
    {"name": "Gacrux",        "gender": "F", "style": "Mature"},
    {"name": "Iapetus",       "gender": "M", "style": "Clear"},
    {"name": "Kore",          "gender": "F", "style": "Firm"},
    {"name": "Laomedeia",     "gender": "F", "style": "Upbeat"},
    {"name": "Leda",          "gender": "F", "style": "Youthful"},
    {"name": "Orus",          "gender": "M", "style": "Firm"},
    {"name": "Puck",          "gender": "M", "style": "Upbeat"},
    {"name": "Pulcherrima",   "gender": "F", "style": "Forward"},
    {"name": "Rasalgethi",    "gender": "M", "style": "Informative"},
    {"name": "Sadachbia",     "gender": "M", "style": "Lively"},
    {"name": "Sadaltager",    "gender": "M", "style": "Knowledgeable"},
    {"name": "Schedar",       "gender": "M", "style": "Even"},
    {"name": "Sulafat",       "gender": "F", "style": "Warm"},
    {"name": "Umbriel",       "gender": "M", "style": "Easy-going"},
    {"name": "Vindemiatrix",  "gender": "F", "style": "Gentle"},
    {"name": "Zephyr",        "gender": "F", "style": "Bright"},
    {"name": "Zubenelgenubi", "gender": "M", "style": "Casual"},
]

GEMINI_MODELS = [
    "gemini-3.1-flash-tts-preview",
    "gemini-2.5-flash-preview-tts",
    "gemini-2.5-pro-preview-tts",
]
DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-tts-preview"

class TTSProvider(ABC):
    """Base class all TTS providers implement."""

    @abstractmethod
    async def synthesize_chunk(
        self,
        text: str,
        voice: str,
        language_code: str,
        speed: float,
        pitch: float,
        style: str,
        chunk_idx: int,
        total_chunks: int,
        max_retries: int,
    ) -> tuple[bytes, int]:
        """Synthesize one text chunk. Returns (audio_bytes, token_count)."""
        ...

    @abstractmethod
    def output_format(self) -> str:
        """Return 'mp3' so the caller knows how to merge."""
        ...

    @abstractmethod
    def get_voices(self, language_code: str) -> list[dict]:
        """Return a list of voice dicts available for the given language."""
        ...


# ═══════════════════════════════════════════════════════════════
# Gemini TTS via Cloud TTS API
# ═══════════════════════════════════════════════════════════════

class GeminiTTSProvider(TTSProvider):
    """Uses google.cloud.texttospeech with a Gemini model_name and ADC credentials.

    Gemini models are accessed through Cloud TTS by passing model_name in
    VoiceSelectionParams — no separate Gemini API key required.
    Supports a `prompt` field for style instructions.
    """

    def __init__(self, model: str = DEFAULT_GEMINI_MODEL):
        from google.cloud import texttospeech
        self._tts = texttospeech
        self._client = texttospeech.TextToSpeechClient()
        self._model = model if model in GEMINI_MODELS else DEFAULT_GEMINI_MODEL

    def output_format(self) -> str:
        return "wav"

    def get_voices(self, language_code: str) -> list[dict]:
        return [
            {"name": v["name"], "gender": v["gender"], "style": v["style"]}
            for v in GEMINI_VOICES
        ]

    async def synthesize_chunk(
        self,
        text: str,
        voice: str,
        language_code: str,
        speed: float,
        pitch: float,
        style: str,
        chunk_idx: int,
        total_chunks: int,
        max_retries: int,
    ) -> tuple[bytes, int]:
        tts = self._tts


        if style.strip():
            synthesis_input = tts.SynthesisInput(text=text, prompt=style.strip())
        else:
            synthesis_input = tts.SynthesisInput(text=text)

        voice_params = tts.VoiceSelectionParams(
            language_code=language_code,
            name=voice,
            model_name=self._model,
        )
        audio_config = tts.AudioConfig(
            audio_encoding=tts.AudioEncoding.LINEAR16,
            sample_rate_hertz=24000,
            speaking_rate=speed,
            pitch=pitch,
        )

        last_error = None
        for attempt in range(max_retries + 1):
            try:
                response = await asyncio.to_thread(
                    self._client.synthesize_speech,
                    input=synthesis_input,
                    voice=voice_params,
                    audio_config=audio_config,
                )
                pcm_bytes = response.audio_content
                if not pcm_bytes:
                    raise RuntimeError("Gemini TTS (Cloud) returned empty audio")
                tokens = math.ceil(len(text) / 4)
                logger.info(f"[GeminiCloud] Chunk {chunk_idx+1}/{total_chunks}: {len(pcm_bytes)} raw PCM bytes")
                return pcm_bytes, tokens
            except Exception as e:
                last_error = e
                if attempt < max_retries:
                    wait = 2 ** (attempt + 1)
                    logger.warning(
                        f"[GeminiCloud] Chunk {chunk_idx+1}/{total_chunks} attempt {attempt+1} failed: {e}. "
                        f"Retry in {wait}s…"
                    )
                    await asyncio.sleep(wait)
                else:
                    logger.error(
                        f"[GeminiCloud] Chunk {chunk_idx+1}/{total_chunks} failed after {max_retries+1} attempts: {e}"
                    )
        raise RuntimeError(f"Gemini TTS (Cloud) chunk failed: {last_error}")


# ═══════════════════════════════════════════════════════════════
# Google Cloud TTS (Chirp 3 HD + WaveNet/Neural2)
# ═══════════════════════════════════════════════════════════════

class CloudTTSProvider(TTSProvider):
    """Uses google.cloud.texttospeech for Chirp 3 HD or WaveNet/Neural2 voices."""

    def __init__(self, variant: str = "chirp"):
        """variant: 'chirp' or 'wavenet'"""
        from google.cloud import texttospeech
        self._tts = texttospeech
        self._client = texttospeech.TextToSpeechClient()
        self._variant = variant  # "chirp" or "wavenet"

    def output_format(self) -> str:
        return "mp3"

    def get_voices(self, language_code: str) -> list[dict]:
        """Fetch voices from Google Cloud API, filtered by variant and language.

        This is a synchronous blocking call (gRPC). The caller should run it
        via asyncio.to_thread() when calling from an async context.
        """
        response = self._client.list_voices(language_code=language_code)
        results: list[dict] = []
        for voice in response.voices:
            name = voice.name  # e.g. "en-US-Chirp3-HD-Charon" or "en-US-Wavenet-A"
            if self._variant == "chirp":
                if "Chirp3-HD" not in name:
                    continue
            else:  # wavenet
                if "Wavenet" not in name and "Neural2" not in name:
                    continue

            gender_map = {0: "?", 1: "M", 2: "F", 3: "N"}
            gender = gender_map.get(voice.ssml_gender, "?")
            sample_rate = voice.natural_sample_rate_hertz

            results.append({
                "name": name,
                "gender": gender,
                "style": "",
                "sampleRate": sample_rate,
            })

        results.sort(key=lambda v: v["name"])
        return results

    async def synthesize_chunk(
        self,
        text: str,
        voice: str,
        language_code: str,
        speed: float,
        pitch: float,
        style: str,
        chunk_idx: int,
        total_chunks: int,
        max_retries: int,
    ) -> tuple[bytes, int]:
        tts = self._tts

        voice_params = tts.VoiceSelectionParams(
            language_code=language_code,
            name=voice,
        )
        audio_config = tts.AudioConfig(
            audio_encoding=tts.AudioEncoding.MP3,
            speaking_rate=speed,
            pitch=pitch,
        )

        # For WaveNet/Neural2 we can wrap in SSML for more control;
        # Chirp 3 HD also supports SSML.
        # But for simple speed/pitch, AudioConfig is sufficient — use plain text.
        synthesis_input = tts.SynthesisInput(text=text)

        last_error = None
        for attempt in range(max_retries + 1):
            try:
                response = await asyncio.to_thread(
                    self._client.synthesize_speech,
                    input=synthesis_input,
                    voice=voice_params,
                    audio_config=audio_config,
                )
                mp3_bytes = response.audio_content
                if not mp3_bytes:
                    raise RuntimeError("Cloud TTS returned empty audio")

                # Token estimate: Google Cloud TTS bills per character
                tokens = len(text)

                logger.info(f"[CloudTTS-{self._variant}] Chunk {chunk_idx+1}/{total_chunks}: {len(mp3_bytes)} MP3 bytes")
                return mp3_bytes, tokens

            except Exception as e:
                last_error = e
                if attempt < max_retries:
                    wait = 2 ** attempt
                    logger.warning(f"[CloudTTS] Chunk {chunk_idx+1}/{total_chunks} attempt {attempt+1} failed: {e}. Retry in {wait}s...")
                    await asyncio.sleep(wait)
                else:
                    logger.error(f"[CloudTTS] Chunk {chunk_idx+1}/{total_chunks} failed after {max_retries+1} attempts: {e}")

        raise RuntimeError(f"Cloud TTS chunk failed: {last_error}")


# ═══════════════════════════════════════════════════════════════
# Factory
# ═══════════════════════════════════════════════════════════════

PROVIDER_NAMES = ["gemini", "chirp", "wavenet"]


def get_tts_provider(provider: str, model: str = "") -> TTSProvider:
    """Factory: return the correct TTSProvider instance."""
    if provider == "gemini":
        return GeminiTTSProvider(model=model)
    elif provider == "chirp":
        return CloudTTSProvider(variant="chirp")
    elif provider == "wavenet":
        return CloudTTSProvider(variant="wavenet")
    else:
        raise ValueError(f"Unknown TTS provider: {provider!r}. Choose from {PROVIDER_NAMES}")


def get_available_voices(provider: str, language_code: str = "en-US") -> list[dict]:
    """Convenience wrapper for voice listing."""
    p = get_tts_provider(provider)
    return p.get_voices(language_code)


# ═══════════════════════════════════════════════════════════════
# Helpers (PCM → WAV)
# ═══════════════════════════════════════════════════════════════

def pcm_to_wav(pcm_data: bytes, sample_rate: int = 24000, channels: int = 1, sample_width: int = 2) -> bytes:
    """Wrap raw PCM (audio/L16) data in a proper WAV header."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_data)
    return buf.getvalue()

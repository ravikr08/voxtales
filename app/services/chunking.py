import re


def chunk_text(text: str, max_chars: int = 3000) -> list[str]:
    """Split text into chunks at natural break points only.

    Priority order for split points:
      1. Double newlines (paragraph breaks)
      2. Single newlines (line breaks)
      3. Sentence endings: । . ! ?
      4. Word boundaries (space) — last resort, never mid-word

    A chunk is never cut mid-sentence unless a single sentence exceeds
    max_chars, in which case it falls back to the next break level.
    """
    if not text or not text.strip():
        return []

    max_chars = max(300, min(max_chars, 5000))

    chunks: list[str] = []
    remaining = text.strip()

    while remaining:
        if len(remaining) <= max_chars:
            chunks.append(remaining)
            break

        # Search window: look within the max_chars limit for a break point
        window = remaining[:max_chars]

        # 1. Prefer double newline (paragraph end)
        pos = window.rfind('\n\n')
        if pos > 0:
            chunks.append(remaining[:pos].strip())
            remaining = remaining[pos:].strip()
            continue

        # 2. Single newline
        pos = window.rfind('\n')
        if pos > 0:
            chunks.append(remaining[:pos].strip())
            remaining = remaining[pos:].strip()
            continue

        # 3. Hindi danda or common sentence-ending punctuation followed by space
        m = None
        for pattern in (r'[।]\s', r'[.!?]\s'):
            for match in re.finditer(pattern, window):
                m = match
            if m:
                break
        if m:
            cut = m.start() + 1  # include the punctuation, exclude trailing space
            chunks.append(remaining[:cut].strip())
            remaining = remaining[cut:].strip()
            continue

        # 4. Word boundary (last space in window)
        pos = window.rfind(' ')
        if pos > 0:
            chunks.append(remaining[:pos].strip())
            remaining = remaining[pos:].strip()
            continue

        # 5. Absolute fallback: no break found — take full window as-is
        chunks.append(remaining[:max_chars])
        remaining = remaining[max_chars:]

    return [c for c in chunks if c]


def estimate_audio_duration(text: str, speed: float = 1.0) -> float:
    """Estimate audio duration in seconds based on word count."""
    words = len(text.split())
    # Average speaking rate ~150 words/min for English, ~130 for Hindi
    wpm = 150 / speed
    return (words / wpm) * 60

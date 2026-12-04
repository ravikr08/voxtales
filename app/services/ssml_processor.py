import re
from html import escape


def text_to_ssml(text: str, tone: str = "normal") -> str:
    """Convert plain text to SSML with automatic enhancements.
    
    Inserts pauses between paragraphs, adjusts pacing based on tone preset.
    """
    # Escape XML special characters in the text content
    paragraphs = re.split(r'\n\s*\n', text.strip())
    paragraphs = [p.strip() for p in paragraphs if p.strip()]

    ssml_parts: list[str] = []

    tone_config = TONE_PRESETS.get(tone, TONE_PRESETS["normal"])

    for i, para in enumerate(paragraphs):
        escaped = escape(para)
        # Wrap paragraph with prosody if tone modifies rate/pitch
        if tone_config["rate"] != "medium" or tone_config["pitch"] != "medium":
            ssml_parts.append(
                f'<prosody rate="{tone_config["rate"]}" pitch="{tone_config["pitch"]}">'
                f'{escaped}'
                f'</prosody>'
            )
        else:
            ssml_parts.append(escaped)

        # Add pauses between paragraphs
        if i < len(paragraphs) - 1:
            ssml_parts.append(f'<break time="{tone_config["paragraph_pause"]}"/>')

    body = "\n".join(ssml_parts)
    return f"<speak>\n{body}\n</speak>"


def validate_ssml(ssml: str) -> bool:
    """Basic validation that SSML is well-formed."""
    ssml = ssml.strip()
    if not ssml.startswith("<speak>") or not ssml.endswith("</speak>"):
        return False
    # Check for basic balanced tags
    open_tags = re.findall(r'<(\w+)[\s>]', ssml)
    close_tags = re.findall(r'</(\w+)>', ssml)
    # speak should be balanced
    if open_tags.count('speak') != close_tags.count('speak'):
        return False
    return True


TONE_PRESETS = {
    "normal": {
        "rate": "medium",
        "pitch": "medium",
        "paragraph_pause": "600ms",
    },
    "horror": {
        "rate": "slow",
        "pitch": "low",
        "paragraph_pause": "1200ms",
    },
    "story": {
        "rate": "medium",
        "pitch": "medium",
        "paragraph_pause": "800ms",
    },
}

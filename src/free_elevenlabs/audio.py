"""Audio helpers: text chunking, SSML safety, format conversion.

SSML safety invariant: user text is XML-escaped by default. Raw SSML is
only passed through when the operator explicitly enables it, and even then
dangerous elements (audio, break with external refs, ...) are stripped.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import xml.sax.saxutils
from io import BytesIO

from free_elevenlabs.models import AudioFormat

_SENTENCE_END = re.compile(r"(?<=[.!?…。！？])\s+")
_SSML_TAG = re.compile(r"<[^>]+>")
_DANGEROUS_SSML = re.compile(
    r"<\s*(audio|break|sub|phoneme|lexicon|mark|desc|metadata|meta)\b[^>]*/?>",
    re.IGNORECASE,
)
_DANGEROUS_SSML_PAIR = re.compile(
    r"<\s*(audio|sub|phoneme|lexicon|desc|metadata)\b[^>]*>.*?</\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_ALLOWED_SSML_TAGS = {"speak", "voice", "prosody", "p", "s", "emphasis", "say-as", "lang"}


def chunk_text(text: str, max_chars: int) -> list[str]:
    """Split text into provider-sized chunks at sentence boundaries."""
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    if len(text) <= max_chars:
        return [text]
    chunks: list[str] = []
    current = ""
    for sentence in _SENTENCE_END.split(text):
        if not sentence:
            continue
        if len(sentence) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            for i in range(0, len(sentence), max_chars):
                chunks.append(sentence[i : i + max_chars])
            continue
        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) <= max_chars:
            current = candidate
        else:
            chunks.append(current)
            current = sentence
    if current:
        chunks.append(current)
    return chunks


def escape_text_for_ssml(text: str) -> str:
    return xml.sax.saxutils.escape(text)


def sanitize_ssml(ssml: str) -> str:
    """Strip dangerous SSML elements and disallowed tags, keep text content."""
    cleaned = _DANGEROUS_SSML_PAIR.sub("", ssml)
    cleaned = _DANGEROUS_SSML.sub("", cleaned)

    def _keep_allowed(match: re.Match[str]) -> str:
        tag = match.group(0)
        name_match = re.match(r"</?\s*([a-zA-Z-]+)", tag)
        if name_match and name_match.group(1).lower() in _ALLOWED_SSML_TAGS:
            return tag
        return ""

    return _SSML_TAG.sub(_keep_allowed, cleaned)


def wrap_ssml(text: str, voice: str, language: str, rate_percent: int = 0) -> str:
    rate = f' rate="{rate_percent:+d}%"' if rate_percent else ""
    return (
        f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
        f'xml:lang="{language}"><voice name="{voice}">'
        f"<prosody{rate}>{escape_text_for_ssml(text)}</prosody></voice></speak>"
    )


def concat_mp3(parts: list[bytes]) -> bytes:
    """Concatenate MP3 streams frame-wise (valid for same-encoder chunks)."""
    return b"".join(parts)


def concat_wav(parts: list[bytes]) -> bytes:
    """Concatenate WAV files with identical parameters via stdlib wave."""
    import wave

    if not parts:
        return b""
    if len(parts) == 1:
        return parts[0]
    out = BytesIO()
    params = None
    frames: list[bytes] = []
    for part in parts:
        with wave.open(BytesIO(part), "rb") as reader:
            if params is None:
                params = reader.getparams()
            frames.append(reader.readframes(reader.getnframes()))
    assert params is not None
    with wave.open(out, "wb") as writer:
        writer.setparams(params)
        for frame in frames:
            writer.writeframes(frame)
    return out.getvalue()


def wav_to_pcm(wav_bytes: bytes) -> bytes:
    import wave

    with wave.open(BytesIO(wav_bytes), "rb") as reader:
        return reader.readframes(reader.getnframes())


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def convert_with_ffmpeg(audio: bytes, source: AudioFormat, target: AudioFormat) -> bytes:
    """Transcode via ffmpeg. Raises RuntimeError if ffmpeg is missing/fails."""
    if not ffmpeg_available():
        raise RuntimeError("ffmpeg is required for this format conversion but was not found")
    fmt_map = {
        AudioFormat.MP3: "mp3",
        AudioFormat.WAV: "wav",
        AudioFormat.OPUS: "opus",
        AudioFormat.FLAC: "flac",
        AudioFormat.PCM: "s16le",
    }
    proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            fmt_map[source],
            "-i",
            "pipe:0",
            "-f",
            fmt_map[target],
            "pipe:1",
        ],
        input=audio,
        capture_output=True,
        timeout=120,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg conversion failed: {proc.stderr.decode(errors='replace')[:300]}")
    return proc.stdout


def ensure_format(audio: bytes, source: AudioFormat, target: AudioFormat) -> bytes:
    """Return `audio` in `target` format, converting when necessary."""
    if source is target:
        return audio
    if source is AudioFormat.WAV and target is AudioFormat.PCM:
        return wav_to_pcm(audio)
    return convert_with_ffmpeg(audio, source, target)

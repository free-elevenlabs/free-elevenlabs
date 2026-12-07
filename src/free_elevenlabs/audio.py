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


# MPEG audio frame tables (Layer III only — every provider here emits
# Layer III MP3). Index 0 and 15 are invalid bitrate indexes.
_MP3_BITRATES_V1 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0)
_MP3_BITRATES_V2 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0)
_MP3_SAMPLE_RATES = {
    3: (44100, 48000, 32000, 0),  # MPEG-1
    2: (22050, 24000, 16000, 0),  # MPEG-2
    0: (11025, 12000, 8000, 0),  # MPEG-2.5
}


def _mp3_duration_seconds(audio: bytes) -> float | None:
    """Sum MP3 frame durations; None when no valid frames are found."""
    pos = 0
    if audio[:3] == b"ID3" and len(audio) >= 10:
        size = (
            (audio[6] & 0x7F) << 21
            | (audio[7] & 0x7F) << 14
            | (audio[8] & 0x7F) << 7
            | (audio[9] & 0x7F)
        )
        pos = 10 + size
    total_samples = 0
    sample_rate = 0
    frames = 0
    while pos + 4 <= len(audio):
        if audio[pos] != 0xFF or (audio[pos + 1] & 0xE0) != 0xE0:
            pos += 1
            continue
        version = (audio[pos + 1] >> 3) & 0x03
        layer = (audio[pos + 1] >> 1) & 0x03
        if version == 1 or layer != 1:  # reserved version / not Layer III
            pos += 1
            continue
        bitrate_index = (audio[pos + 2] >> 4) & 0x0F
        rate_index = (audio[pos + 2] >> 2) & 0x03
        padding = (audio[pos + 2] >> 1) & 0x01
        bitrates = _MP3_BITRATES_V1 if version == 3 else _MP3_BITRATES_V2
        bitrate_kbps = bitrates[bitrate_index]
        rate = _MP3_SAMPLE_RATES[version][rate_index]
        if bitrate_kbps == 0 or rate == 0:
            pos += 1
            continue
        if version == 3:
            frame_length = (144 * bitrate_kbps * 1000) // rate + padding
            samples = 1152
        else:
            frame_length = (72 * bitrate_kbps * 1000) // rate + padding
            samples = 576
        if frame_length < 4:
            pos += 1
            continue
        total_samples += samples
        sample_rate = rate
        frames += 1
        pos += frame_length
    if frames == 0 or sample_rate == 0:
        return None
    return total_samples / sample_rate


def probe_duration_seconds(audio: bytes, audio_format: AudioFormat) -> float | None:
    """Real duration of encoded audio, or None when it cannot be probed.

    WAV is exact via the stdlib wave module; MP3 is summed frame-wise.
    Other formats return None and callers fall back to estimation.
    """
    if not audio:
        return None
    if audio_format is AudioFormat.WAV:
        import wave

        try:
            with wave.open(BytesIO(audio), "rb") as reader:
                rate = reader.getframerate()
                if rate <= 0:
                    return None
                return reader.getnframes() / rate
        except (wave.Error, EOFError):
            return None
    if audio_format is AudioFormat.MP3:
        return _mp3_duration_seconds(audio)
    return None

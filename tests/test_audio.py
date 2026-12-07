"""Audio helpers: chunking, SSML safety, WAV concatenation."""

from __future__ import annotations

import wave
from io import BytesIO

from free_elevenlabs.audio import (
    chunk_text,
    concat_wav,
    escape_text_for_ssml,
    sanitize_ssml,
    wrap_ssml,
)


def _make_wav(frames: int = 100) -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(22050)
        writer.writeframes(b"\x01\x00" * frames)
    return buffer.getvalue()


def test_chunk_short_text_unchanged() -> None:
    assert chunk_text("hello", 100) == ["hello"]


def test_chunk_splits_at_sentences() -> None:
    text = "First sentence here. Second sentence follows. Third one too."
    chunks = chunk_text(text, 30)
    assert all(len(c) <= 30 for c in chunks)
    assert " ".join(chunks).replace("  ", " ") == text


def test_chunk_hard_splits_giant_sentence() -> None:
    chunks = chunk_text("x" * 250, 100)
    assert [len(c) for c in chunks] == [100, 100, 50]


def test_escape_text_for_ssml() -> None:
    assert escape_text_for_ssml('a < b & "c"') == "a &lt; b &amp; \"c\""


def test_sanitize_ssml_strips_audio_and_unknown_tags() -> None:
    hostile = (
        '<speak><audio src="https://evil.example/x.mp3"/>'
        '<script>alert(1)</script><prosody rate="+10%">hi</prosody></speak>'
    )
    cleaned = sanitize_ssml(hostile)
    assert "audio" not in cleaned
    assert "script" not in cleaned
    assert "evil.example" not in cleaned
    assert '<prosody rate="+10%">hi</prosody>' in cleaned


def test_wrap_ssml_escapes_text() -> None:
    ssml = wrap_ssml('a < b', "en-US-JennyNeural", "en-US")
    assert "a &lt; b" in ssml
    assert 'name="en-US-JennyNeural"' in ssml


def test_concat_wav_preserves_frames() -> None:
    joined = concat_wav([_make_wav(100), _make_wav(50)])
    with wave.open(BytesIO(joined), "rb") as reader:
        assert reader.getnframes() == 150
        assert reader.getframerate() == 22050

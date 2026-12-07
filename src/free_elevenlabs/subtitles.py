"""Subtitle timing: segments, SRT/VTT rendering, scene splitting.

Timing honesty contract: every segment set carries a TimingSource.
PROVIDER_EXACT means the provider reported real sentence boundaries for
the audio. ESTIMATED means timings were allocated proportionally across
sentences using the audio's real duration — close, but not frame-exact.
Callers must surface the source; estimated timings are never presented
as exact.
"""

from __future__ import annotations

import re

from free_elevenlabs.models import TimedSegment, TimingSource

__all__ = [
    "TimedSegment",
    "TimingSource",
    "allocate_timings",
    "estimate_duration_seconds",
    "format_srt",
    "format_vtt",
    "normalize_segments",
    "offset_segments",
    "parse_scenes",
    "split_sentences",
]


# Latin sentence ends require following whitespace (so "3.14" survives);
# CJK sentence ends split even without a space.
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+|(?<=[。！？])\s*")
_CLAUSE_SPLIT = re.compile(r"(?<=[,;:—–])\s+")
_SCENE_MARKER = re.compile(r"^\s*\[scene(?::[^\]]*)?\]\s*$", re.IGNORECASE)
_SCENE_MARKER_LIKE = re.compile(r"^\s*\[scene\b", re.IGNORECASE)

#: Subtitle cues longer than this are split at clause boundaries.
_MAX_CUE_CHARS = 110
#: Fallback speaking rate when audio duration cannot be probed.
_CHARS_PER_SECOND = 12.5


def split_sentences(text: str) -> list[str]:
    """Split text into subtitle-sized sentences.

    Splits at sentence punctuation (Latin and CJK), then breaks over-long
    sentences at clause boundaries so cues stay readable.
    """
    sentences: list[str] = []
    for part in _SENTENCE_END.split(text.replace("\r\n", "\n")):
        cleaned = " ".join(part.split())
        if not cleaned:
            continue
        if len(cleaned) <= _MAX_CUE_CHARS:
            sentences.append(cleaned)
            continue
        current = ""
        for clause in _CLAUSE_SPLIT.split(cleaned):
            pieces = [clause]
            if len(clause) > _MAX_CUE_CHARS:
                pieces = _wrap_words(clause)
            for piece in pieces:
                candidate = f"{current} {piece}".strip() if current else piece
                if len(candidate) <= _MAX_CUE_CHARS:
                    current = candidate
                else:
                    if current:
                        sentences.append(current)
                    current = piece
        if current:
            sentences.append(current)
    return sentences


def _wrap_words(text: str) -> list[str]:
    """Hard-wrap an over-long clause at word boundaries."""
    pieces: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip() if current else word
        if len(candidate) <= _MAX_CUE_CHARS:
            current = candidate
        else:
            if current:
                pieces.append(current)
            current = word
    if current:
        pieces.append(current)
    return pieces


def estimate_duration_seconds(text: str, speed: float = 1.0) -> float:
    """Rough duration estimate used only when probing audio fails."""
    rate = _CHARS_PER_SECOND * max(0.25, min(4.0, speed))
    return max(0.5, len(text) / rate)


def allocate_timings(
    sentences: list[str], duration: float
) -> list[TimedSegment]:
    """Allocate `duration` across sentences proportionally to length.

    The last segment ends exactly at `duration`; boundaries are
    monotonic. This is the ESTIMATED path — real speech pauses vary.
    """
    if not sentences:
        return []
    if duration <= 0:
        raise ValueError("duration must be positive")
    weights = [max(1, len(sentence)) for sentence in sentences]
    total = sum(weights)
    segments: list[TimedSegment] = []
    cursor = 0.0
    for index, (sentence, weight) in enumerate(zip(sentences, weights, strict=True)):
        if index == len(sentences) - 1:
            end = duration
        else:
            end = cursor + duration * weight / total
        segments.append(TimedSegment(start=cursor, end=end, text=sentence))
        cursor = end
    return segments


def normalize_segments(segments: list[TimedSegment]) -> list[TimedSegment]:
    """Sort by start and clamp overlaps (providers can report a cue end
    a frame past the next cue's start; SRT/VTT players dislike that)."""
    ordered = sorted(segments, key=lambda s: (s.start, s.end))
    normalized: list[TimedSegment] = []
    for index, segment in enumerate(ordered):
        end = segment.end
        if index + 1 < len(ordered):
            end = min(end, ordered[index + 1].start)
        if end <= segment.start:
            end = segment.start + 0.001
        normalized.append(TimedSegment(start=segment.start, end=end, text=segment.text))
    return normalized


def offset_segments(
    segments: list[TimedSegment], offset: float
) -> list[TimedSegment]:
    return [
        TimedSegment(start=s.start + offset, end=s.end + offset, text=s.text)
        for s in segments
    ]


def _format_timestamp(seconds: float, separator: str) -> str:
    if seconds < 0:
        raise ValueError("timestamp must be non-negative")
    total_ms = int(round(seconds * 1000))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, ms = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{ms:03d}"


def format_srt(segments: list[TimedSegment]) -> str:
    blocks = [
        f"{index}\n"
        f"{_format_timestamp(seg.start, ',')} --> {_format_timestamp(seg.end, ',')}\n"
        f"{seg.text}"
        for index, seg in enumerate(segments, start=1)
    ]
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def format_vtt(segments: list[TimedSegment]) -> str:
    blocks = [
        f"{_format_timestamp(seg.start, '.')} --> {_format_timestamp(seg.end, '.')}\n{seg.text}"
        for seg in segments
    ]
    body = "\n\n".join(blocks)
    return f"WEBVTT\n\n{body}\n" if body else "WEBVTT\n"


def parse_scenes(script: str) -> list[str]:
    """Split a narration script into scenes.

    Scenes are blank-line separated paragraphs. A line containing only
    `[scene]` (or `[scene: title]`) starts a new scene explicitly and
    takes precedence: text before the first marker is its own scene.
    A malformed marker (starts with `[scene` but never closes) raises
    ValueError so the caller can report a clear error instead of
    silently narrating the marker text.
    """
    lines = script.replace("\r\n", "\n").split("\n")
    for line in lines:
        if _SCENE_MARKER_LIKE.match(line) and not _SCENE_MARKER.match(line):
            raise ValueError(f"malformed scene marker: {line.strip()!r} (expected [scene] or [scene: title])")
    if any(_SCENE_MARKER.match(line) for line in lines):
        scenes: list[str] = []
        current: list[str] = []
        for line in lines:
            if _SCENE_MARKER.match(line):
                scenes.append("\n".join(current))
                current = []
            else:
                current.append(line)
        scenes.append("\n".join(current))
        return [" ".join(scene.split()) for scene in scenes if scene.split()]
    paragraphs = re.split(r"\n\s*\n", script)
    return [" ".join(paragraph.split()) for paragraph in paragraphs if paragraph.split()]

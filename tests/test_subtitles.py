"""Subtitle timing tests: formatting, allocation, scenes, durations."""

from __future__ import annotations

from pathlib import Path

import pytest

from free_elevenlabs.audio import probe_duration_seconds
from free_elevenlabs.models import AudioFormat, TimedSegment, TimingSource
from free_elevenlabs.narration import narrate_script
from free_elevenlabs.router import Router
from free_elevenlabs.subtitles import (
    allocate_timings,
    format_srt,
    format_vtt,
    offset_segments,
    parse_scenes,
    split_sentences,
)
from tests.conftest import FakeProvider, make_voice

SAMPLE_MP3 = (
    Path(__file__).resolve().parent.parent / "examples" / "samples" / "aria-edge.mp3"
)


def test_format_srt_exact() -> None:
    segments = [
        TimedSegment(0.0, 1.5, "Hello world."),
        TimedSegment(1.5, 62.25, "Second cue."),
    ]
    assert format_srt(segments) == (
        "1\n00:00:00,000 --> 00:00:01,500\nHello world.\n\n"
        "2\n00:00:01,500 --> 00:01:02,250\nSecond cue.\n"
    )


def test_format_vtt_exact() -> None:
    segments = [TimedSegment(0.0, 2.0, "Hi.")]
    assert format_vtt(segments) == "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nHi.\n"


def test_format_empty() -> None:
    assert format_srt([]) == ""
    assert format_vtt([]) == "WEBVTT\n"


def test_timestamp_hours_and_rounding() -> None:
    segments = [TimedSegment(3661.5, 3662.0, "Late.")]
    assert "01:01:01,500 --> 01:01:02,000" in format_srt(segments)


def test_split_sentences_latin_and_cjk() -> None:
    assert split_sentences("One. Two! Three?") == ["One.", "Two!", "Three?"]
    assert split_sentences("一。二！三？") == ["一。", "二！", "三？"]


def test_split_sentences_long_clause_split() -> None:
    text = ("word " * 40).strip() + ", " + ("more " * 40).strip() + "."
    cues = split_sentences(text)
    assert len(cues) >= 2
    assert all(len(cue) <= 130 for cue in cues)


def test_split_sentences_unicode_vietnamese() -> None:
    cues = split_sentences("Xin chào thế giới. Đây là câu thứ hai!")
    assert cues == ["Xin chào thế giới.", "Đây là câu thứ hai!"]


def test_allocate_timings_proportional_and_exact_end() -> None:
    segments = allocate_timings(["12345", "123456789012345"], 10.0)
    assert segments[0].start == 0.0
    assert segments[0].end == pytest.approx(2.5)
    assert segments[1].start == pytest.approx(2.5)
    assert segments[1].end == 10.0


def test_allocate_timings_monotonic() -> None:
    segments = allocate_timings(split_sentences("A. B. C. D. E."), 7.3)
    for prev, cur in zip(segments, segments[1:], strict=False):
        assert cur.start == prev.end
        assert cur.end > cur.start
    assert segments[-1].end == 7.3


def test_allocate_timings_rejects_bad_duration() -> None:
    with pytest.raises(ValueError):
        allocate_timings(["x"], 0.0)
    assert allocate_timings([], 5.0) == []


def test_offset_segments() -> None:
    shifted = offset_segments([TimedSegment(0.0, 1.0, "a")], 12.5)
    assert shifted == [TimedSegment(12.5, 13.5, "a")]


def test_parse_scenes_paragraphs() -> None:
    script = "Scene one text.\nStill one.\n\nScene two.\n\n\nScene three."
    assert parse_scenes(script) == ["Scene one text. Still one.", "Scene two.", "Scene three."]


def test_parse_scenes_markers() -> None:
    script = "Intro.\n\n[scene]\nMiddle part.\n\n[scene: finale]\nThe end."
    assert parse_scenes(script) == ["Intro.", "Middle part.", "The end."]


def test_parse_scenes_marker_only() -> None:
    assert parse_scenes("[scene]\nOnly scene.") == ["Only scene."]


def test_parse_scenes_malformed_marker() -> None:
    with pytest.raises(ValueError, match="malformed scene marker"):
        parse_scenes("[scene\nBroken marker text.")


def test_parse_scenes_empty() -> None:
    assert parse_scenes("") == []
    assert parse_scenes("   \n\n  ") == []


def test_probe_duration_real_mp3() -> None:
    duration = probe_duration_seconds(SAMPLE_MP3.read_bytes(), AudioFormat.MP3)
    assert duration is not None
    assert 1.0 < duration < 30.0


def test_probe_duration_garbage_returns_none() -> None:
    assert probe_duration_seconds(b"not audio at all", AudioFormat.MP3) is None
    assert probe_duration_seconds(b"", AudioFormat.MP3) is None
    assert probe_duration_seconds(b"FAKE-AUDIO:hi", AudioFormat.WAV) is None


def _fake_router(tmp_path: Path) -> Router:
    from free_elevenlabs.quota import QuotaLedger

    provider = FakeProvider("edge", [make_voice("edge", "en-US-AriaNeural", tier=2)], limit=None)
    return Router([provider], QuotaLedger(tmp_path / "q.json"), provider_order=("edge",))  # type: ignore[list-item]


async def test_narrate_offsets_across_scenes(tmp_path: Path) -> None:
    router = _fake_router(tmp_path)
    voice = router.catalog.resolve("alloy")
    assert voice is not None
    narration = await narrate_script(
        router, "First scene here. Two sentences!\n\nSecond scene now.", voice
    )
    assert len(narration.scenes) == 2
    first, second = narration.scenes
    assert first.segments[0].start == 0.0
    assert second.segments[0].start == pytest.approx(first.duration_seconds)
    assert narration.segments[-1].end == pytest.approx(narration.total_duration_seconds)
    assert narration.timing_source is TimingSource.ESTIMATED


async def test_narrate_gap_shifts_timeline(tmp_path: Path) -> None:
    router = _fake_router(tmp_path)
    voice = router.catalog.resolve("alloy")
    assert voice is not None
    narration = await narrate_script(router, "One.\n\nTwo.", voice, gap_seconds=0.5)
    first, second = narration.scenes
    assert second.segments[0].start == pytest.approx(first.duration_seconds + 0.5)
    assert narration.total_duration_seconds == pytest.approx(
        first.duration_seconds + 0.5 + second.duration_seconds
    )


async def test_narrate_empty_script_rejected(tmp_path: Path) -> None:
    router = _fake_router(tmp_path)
    voice = router.catalog.resolve("alloy")
    assert voice is not None
    with pytest.raises(ValueError, match="no scenes"):
        await narrate_script(router, "  \n\n ", voice)


async def test_narrate_long_scene_and_unicode(tmp_path: Path) -> None:
    router = _fake_router(tmp_path)
    voice = router.catalog.resolve("alloy")
    assert voice is not None
    long_scene = "Xin chào. " * 1000  # ~11k chars, Vietnamese
    narration = await narrate_script(router, long_scene, voice)
    assert len(narration.scenes) == 1
    assert narration.scenes[0].duration_seconds > 0
    assert narration.segments


async def test_synthesize_timed_estimated_path(tmp_path: Path) -> None:
    router = _fake_router(tmp_path)
    voice = router.catalog.resolve("alloy")
    assert voice is not None
    timed = await router.synthesize_timed("Hello world. This is timed.", voice)
    assert timed.timing_source is TimingSource.ESTIMATED
    assert [s.text for s in timed.segments] == ["Hello world.", "This is timed."]
    assert timed.segments[-1].end == pytest.approx(timed.duration_seconds)


class TimedFakeProvider(FakeProvider):
    async def synthesize_timed(self, request):  # type: ignore[no-untyped-def]
        self.calls.append(request.text)
        return b"FAKE-AUDIO:timed", [
            TimedSegment(0.0, 1.25, "Hello world."),
            TimedSegment(1.25, 3.0, "Exact boundaries."),
        ]


async def test_synthesize_timed_provider_exact_path(tmp_path: Path) -> None:
    from free_elevenlabs.quota import QuotaLedger

    provider = TimedFakeProvider(
        "edge", [make_voice("edge", "en-US-AriaNeural", tier=2)], limit=None
    )
    router = Router([provider], QuotaLedger(tmp_path / "q.json"), provider_order=("edge",))  # type: ignore[list-item]
    voice = router.catalog.resolve("alloy")
    assert voice is not None
    timed = await router.synthesize_timed("Hello world. Exact boundaries.", voice)
    assert timed.timing_source is TimingSource.PROVIDER_EXACT
    assert timed.duration_seconds == pytest.approx(3.0)
    assert timed.segments[1].start == 1.25


def test_edge_boundary_metadata_parsing() -> None:
    from free_elevenlabs.providers.edge import EdgeProvider

    payload = (
        '{"Metadata":[{"Type":"SentenceBoundary","Data":{"Offset":1000000,'
        '"Duration":20000000,"text":{"Text":"Hello world.","Length":12,'
        '"BoundaryType":"SentenceBoundary"}}}]}'
    )
    segments = EdgeProvider._parse_boundary_metadata(payload)
    assert segments == [TimedSegment(0.1, 2.1, "Hello world.")]
    assert EdgeProvider._parse_boundary_metadata("not json") == []

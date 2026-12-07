"""Batch video narration: script -> per-scene audio + combined subtitles.

A script is split into scenes (see subtitles.parse_scenes). Each scene
is synthesized separately so video editors can align one clip per
scene, and a combined subtitle track is built by offsetting each
scene's segments by the real durations of the scenes before it.
"""

from __future__ import annotations

from dataclasses import dataclass

from free_elevenlabs.models import AudioFormat, TimedSegment, TimingSource, Voice
from free_elevenlabs.router import Router
from free_elevenlabs.subtitles import offset_segments, parse_scenes


@dataclass(frozen=True)
class SceneNarration:
    index: int  # 1-based
    text: str
    audio: bytes
    audio_format: AudioFormat
    provider: str
    voice_id: str
    commercial_rights: str
    duration_seconds: float
    segments: tuple[TimedSegment, ...]  # offset to combined timeline
    timing_source: TimingSource


@dataclass(frozen=True)
class Narration:
    scenes: tuple[SceneNarration, ...]
    segments: tuple[TimedSegment, ...]  # all scenes, combined timeline
    total_duration_seconds: float
    timing_source: TimingSource  # PROVIDER_EXACT only if every scene is


async def narrate_script(
    router: Router,
    script: str,
    voice: Voice,
    audio_format: AudioFormat = AudioFormat.MP3,
    speed: float = 1.0,
    gap_seconds: float = 0.0,
) -> Narration:
    """Synthesize every scene of `script` and build the combined track.

    Raises ValueError for an empty script or malformed scene markers;
    RouterError propagates when every provider fails for a scene.
    """
    if gap_seconds < 0:
        raise ValueError("gap_seconds must be non-negative")
    scene_texts = parse_scenes(script)
    if not scene_texts:
        raise ValueError("script contains no scenes (empty or whitespace only)")
    scenes: list[SceneNarration] = []
    combined: list[TimedSegment] = []
    cursor = 0.0
    all_exact = True
    for index, text in enumerate(scene_texts, start=1):
        timed = await router.synthesize_timed(
            text, voice, audio_format=audio_format, speed=speed
        )
        offset = offset_segments(list(timed.segments), cursor)
        combined.extend(offset)
        if timed.timing_source is not TimingSource.PROVIDER_EXACT:
            all_exact = False
        scenes.append(
            SceneNarration(
                index=index,
                text=text,
                audio=timed.result.audio,
                audio_format=timed.result.audio_format,
                provider=timed.result.provider,
                voice_id=timed.result.voice_id,
                commercial_rights=timed.result.commercial_rights.value,
                duration_seconds=timed.duration_seconds,
                segments=tuple(offset),
                timing_source=timed.timing_source,
            )
        )
        cursor += timed.duration_seconds + gap_seconds
    total = cursor - gap_seconds if scenes else 0.0
    return Narration(
        scenes=tuple(scenes),
        segments=tuple(combined),
        total_duration_seconds=total,
        timing_source=TimingSource.PROVIDER_EXACT if all_exact else TimingSource.ESTIMATED,
    )

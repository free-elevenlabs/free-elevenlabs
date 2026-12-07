"""Core data models for the free-elevenlabs router.

Invariant: every synthesis result carries the provider that produced it and
the commercial-rights label of that provider's output, so callers can always
tell what they may do with the audio they received.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class CommercialRights(str, Enum):
    """Commercial-use status of audio produced by a provider/voice."""

    ALLOWED = "allowed"
    ALLOWED_WITH_DISCLOSURE = "allowed_with_disclosure"
    NON_COMMERCIAL = "non_commercial"
    UNOFFICIAL_UNCLEAR = "unofficial_unclear"
    PER_VOICE_LICENSE = "per_voice_license"


class AudioFormat(str, Enum):
    MP3 = "mp3"
    WAV = "wav"
    OPUS = "opus"
    FLAC = "flac"
    PCM = "pcm"

    @property
    def media_type(self) -> str:
        return {
            AudioFormat.MP3: "audio/mpeg",
            AudioFormat.WAV: "audio/wav",
            AudioFormat.OPUS: "audio/opus",
            AudioFormat.FLAC: "audio/flac",
            AudioFormat.PCM: "audio/L16",
        }[self]


@dataclass(frozen=True)
class Voice:
    """One voice in the unified catalog.

    `id` is the router-wide identifier in `provider:provider-voice` form.
    `provider_voice` is the name the provider itself expects.
    """

    id: str
    provider: str
    provider_voice: str
    language: str
    gender: str
    name: str
    commercial_rights: CommercialRights
    quality_tier: int  # lower is better; used for failover ordering
    description: str = ""


@dataclass(frozen=True)
class SynthesisRequest:
    text: str
    voice: Voice
    audio_format: AudioFormat = AudioFormat.MP3
    speed: float = 1.0
    ssml: bool = False

    @property
    def char_count(self) -> int:
        return len(self.text)


@dataclass(frozen=True)
class SynthesisResult:
    audio: bytes
    audio_format: AudioFormat
    provider: str
    voice_id: str
    commercial_rights: CommercialRights
    chars_billed: int
    latency_ms: float
    fell_back_from: tuple[str, ...] = field(default_factory=tuple)


class TimingSource(str, Enum):
    """Where subtitle timings came from. Estimated timings must never be
    presented as provider-exact."""

    PROVIDER_EXACT = "provider_exact"
    ESTIMATED = "estimated"


@dataclass(frozen=True)
class TimedSegment:
    """One subtitle cue: [start, end) seconds of audio plus its text."""

    start: float
    end: float
    text: str


@dataclass(frozen=True)
class TimedSynthesis:
    """A synthesis result with subtitle segments and real duration."""

    result: SynthesisResult
    segments: tuple[TimedSegment, ...]
    timing_source: TimingSource
    duration_seconds: float


@dataclass(frozen=True)
class ProviderHealth:
    provider: str
    available: bool
    configured: bool
    detail: str
    quota_used: int
    quota_limit: int | None  # None means unlimited (local providers)

    @property
    def quota_remaining(self) -> int | None:
        if self.quota_limit is None:
            return None
        return max(0, self.quota_limit - self.quota_used)

"""Unified voice catalog and headline quota math.

The headline numbers are sums of published recurring free-tier quotas
(verified 2026-12-08). One-time credits are excluded. The arithmetic is
printed in the README so anyone can check it.
"""

from __future__ import annotations

from dataclasses import dataclass

from free_elevenlabs.models import Voice
from free_elevenlabs.providers.base import Provider


@dataclass(frozen=True)
class QuotaLine:
    provider: str
    tier: str
    chars_per_month: int
    premium_neural: bool
    source_url: str
    note: str


QUOTA_LINES: tuple[QuotaLine, ...] = (
    QuotaLine(
        provider="Google Cloud TTS",
        tier="Neural2",
        chars_per_month=1_000_000,
        premium_neural=True,
        source_url="https://cloud.google.com/text-to-speech/pricing",
        note="Recurring monthly allowance; billing must be enabled on your project.",
    ),
    QuotaLine(
        provider="Azure AI Speech",
        tier="Neural (F0 free tier)",
        chars_per_month=500_000,
        premium_neural=True,
        source_url="https://azure.microsoft.com/en-us/pricing/details/speech/",
        note="Recurring monthly allowance on the F0 free tier.",
    ),
    QuotaLine(
        provider="Google Cloud TTS",
        tier="Standard / WaveNet",
        chars_per_month=4_000_000,
        premium_neural=False,
        source_url="https://cloud.google.com/text-to-speech/pricing",
        note="Recurring monthly allowance; WaveNet is neural, Standard is the classic tier.",
    ),
)

#: Additional published per-family allowances, listed for completeness but
#: NOT counted in the headline (conservative arithmetic).
EXTRA_QUOTA_LINES: tuple[QuotaLine, ...] = (
    QuotaLine(
        provider="Google Cloud TTS",
        tier="Chirp 3 HD",
        chars_per_month=1_000_000,
        premium_neural=True,
        source_url="https://cloud.google.com/text-to-speech/pricing",
        note="Per-family allowance; not counted in the headline.",
    ),
    QuotaLine(
        provider="Google Cloud TTS",
        tier="Studio",
        chars_per_month=1_000_000,
        premium_neural=True,
        source_url="https://cloud.google.com/text-to-speech/pricing",
        note="Per-family allowance; not counted in the headline.",
    ),
)

CHARS_PER_MINUTE = 750  # typical narration pace used for hour estimates


def headline_premium_chars() -> int:
    return sum(line.chars_per_month for line in QUOTA_LINES if line.premium_neural)


def headline_total_chars() -> int:
    return sum(line.chars_per_month for line in QUOTA_LINES)


def chars_to_hours(chars: int) -> float:
    return chars / CHARS_PER_MINUTE / 60.0


# OpenAI voice names mapped to router voice IDs so existing OpenAI SDK code
# works unchanged. Resolution falls through the failover chain if the
# primary provider is unconfigured or out of quota.
OPENAI_VOICE_ALIASES: dict[str, str] = {
    "alloy": "edge:en-US-AriaNeural",
    "echo": "edge:en-US-GuyNeural",
    "fable": "edge:en-GB-SoniaNeural",
    "onyx": "edge:en-US-ChristopherNeural",
    "nova": "edge:en-US-JennyNeural",
    "shimmer": "edge:en-AU-NatashaNeural",
    "coral": "kokoro:af_heart",
    "ash": "kokoro:am_adam",
    "ballad": "kokoro:bf_emma",
    "sage": "kokoro:af_bella",
    "verse": "kokoro:bm_george",
    "marin": "kokoro:af_nicole",
    "cedar": "kokoro:am_michael",
}

# Model names accepted on the OpenAI-compatible surface. "tts-1" and
# "tts-1-hd" trigger automatic quality-ordered routing; a provider name
# pins routing to that provider.
AUTO_MODELS = {"tts-1", "tts-1-hd", "free-elevenlabs", "auto"}


class VoiceCatalog:
    def __init__(self, providers: list[Provider]) -> None:
        self._by_id: dict[str, Voice] = {}
        for provider in providers:
            for voice in provider.voices():
                self._by_id[voice.id] = voice

    def all_voices(self) -> list[Voice]:
        return sorted(self._by_id.values(), key=lambda v: (v.quality_tier, v.id))

    def get(self, voice_id: str) -> Voice | None:
        return self._by_id.get(voice_id)

    def resolve(self, requested: str) -> Voice | None:
        """Resolve a user-supplied voice name to a catalog voice.

        Accepts: exact catalog ID (`edge:en-US-AriaNeural`), OpenAI alias
        (`alloy`), or a bare provider voice name (`en-US-AriaNeural`).
        """
        if requested in self._by_id:
            return self._by_id[requested]
        alias = OPENAI_VOICE_ALIASES.get(requested.lower())
        if alias and alias in self._by_id:
            return self._by_id[alias]
        for voice in self._by_id.values():
            if voice.provider_voice == requested:
                return voice
        return None

    def best_for_language(self, language: str, exclude_providers: set[str]) -> Voice | None:
        candidates = [
            v
            for v in self._by_id.values()
            if v.language == language and v.provider not in exclude_providers
        ]
        if not candidates:
            candidates = [
                v
                for v in self._by_id.values()
                if v.language.split("-")[0] == language.split("-")[0]
                and v.provider not in exclude_providers
            ]
        if not candidates:
            return None
        return min(candidates, key=lambda v: (v.quality_tier, v.id))

    def default_voice(self) -> Voice:
        resolved = self.resolve("alloy")
        assert resolved is not None
        return resolved

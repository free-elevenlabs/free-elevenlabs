"""Provider abstraction.

A provider turns a SynthesisRequest into audio bytes. Providers must raise
ProviderError subclasses (never bare exceptions) for expected failures so the
router can fail over deterministically. Providers must never log API keys.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from free_elevenlabs.models import AudioFormat, SynthesisRequest, TimedSegment, Voice


class ProviderError(Exception):
    """Base class for expected provider failures."""

    def __init__(self, provider: str, message: str) -> None:
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
        self.message = message


class ProviderUnavailable(ProviderError):
    """Provider is not configured or its dependency is missing."""


class ProviderQuotaExhausted(ProviderError):
    """Provider reported quota exhaustion (or local ledger says so)."""


class ProviderRejected(ProviderError):
    """Provider rejected the request itself (bad voice, bad SSML, ...)."""


class ProviderTransient(ProviderError):
    """Transient failure (network, 5xx, rate limit): safe to fail over."""


@runtime_checkable
class Provider(Protocol):
    """Contract every TTS provider adapter implements."""

    name: str
    #: Monthly free character limit under the user's own account, or None
    #: for unlimited local providers. Used by the quota ledger hard-stop.
    monthly_free_chars: int | None
    #: Formats this provider can emit natively.
    native_formats: frozenset[AudioFormat]

    def is_configured(self) -> bool:
        """True when credentials/dependencies needed to run are present."""
        ...

    def config_hint(self) -> str:
        """One-line human hint on how to enable this provider."""
        ...

    def voices(self) -> list[Voice]:
        """Voices this provider contributes to the unified catalog."""
        ...

    def quota_bucket(self, voice: Voice) -> tuple[str, int | None]:
        """(ledger bucket name, monthly free limit) for this voice.

        Most providers have one bucket. Google has per-family allowances
        (Neural2 1M, Standard/WaveNet 4M), so it overrides this.
        """
        return (self.name, self.monthly_free_chars)

    async def synthesize(self, request: SynthesisRequest) -> bytes:
        """Synthesize audio in request.audio_format (must be native)."""
        ...

    async def health(self) -> tuple[bool, str]:
        """(reachable, detail) probe; must not consume quota."""
        ...


@runtime_checkable
class TimedProvider(Protocol):
    """Optional extension: providers that report real sentence boundaries.

    Implementations return (audio, segments) where segment times are
    seconds from the start of the returned audio. The router labels
    these PROVIDER_EXACT; providers without this method get estimated
    timings from the router.
    """

    async def synthesize_timed(
        self, request: SynthesisRequest
    ) -> tuple[bytes, list[TimedSegment]]:
        ...

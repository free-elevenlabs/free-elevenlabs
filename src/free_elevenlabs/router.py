"""Quota-aware, quality-ordered failover router.

Routing contract:
1. The requested voice's provider is tried first (if configured and its
   free quota can cover the request).
2. On transient failure or quota exhaustion, the router fails over to the
   best available voice in the same language on the next provider, in
   quality order. Voice identity changes on failover; the result metadata
   always names the provider/voice that actually spoke.
3. The quota ledger hard-stops cloud providers at their free limit: a
   request that would cross the limit is never sent to that provider.
4. If every provider fails, RouterError lists every failure.
"""

from __future__ import annotations

import time

from collections.abc import Awaitable, Callable

from free_elevenlabs.audio import probe_duration_seconds
from free_elevenlabs.catalog import VoiceCatalog
from free_elevenlabs.models import (
    AudioFormat,
    ProviderHealth,
    SynthesisRequest,
    SynthesisResult,
    TimedSegment,
    TimedSynthesis,
    TimingSource,
    Voice,
)
from free_elevenlabs.subtitles import (
    allocate_timings,
    estimate_duration_seconds,
    normalize_segments,
    split_sentences,
)
from free_elevenlabs.providers.base import (
    Provider,
    ProviderError,
    ProviderQuotaExhausted,
    ProviderRejected,
    ProviderUnavailable,
)
from free_elevenlabs.quota import QuotaLedger


class RouterError(Exception):
    def __init__(self, failures: list[str]) -> None:
        super().__init__("; ".join(failures) if failures else "no provider available")
        self.failures = failures


class Router:
    def __init__(
        self,
        providers: list[Provider],
        ledger: QuotaLedger,
        provider_order: tuple[str, ...] = ("google", "azure", "edge", "kokoro", "piper"),
    ) -> None:
        self._providers = {p.name: p for p in providers}
        self._order = [name for name in provider_order if name in self._providers]
        for name in self._providers:
            if name not in self._order:
                self._order.append(name)
        self._ledger = ledger
        self.catalog = VoiceCatalog(providers)

    def provider(self, name: str) -> Provider | None:
        return self._providers.get(name)

    def providers_in_order(self) -> list[Provider]:
        return [self._providers[name] for name in self._order]

    def _candidate_voices(
        self, requested: Voice, pinned_provider: str | None
    ) -> list[Voice]:
        """Ordered failover chain starting at the requested voice."""
        chain: list[Voice] = [requested]
        tried = {requested.provider}
        if pinned_provider is not None:
            return chain
        for name in self._order:
            if name in tried:
                continue
            fallback = self.catalog.best_for_language(requested.language, tried)
            if fallback is not None:
                chain.append(fallback)
                tried.add(fallback.provider)
        return chain

    async def _run_chain(
        self,
        text: str,
        voice: Voice,
        audio_format: AudioFormat,
        speed: float,
        pinned_provider: str | None,
        synth: Callable[
            [Provider, SynthesisRequest],
            Awaitable[tuple[bytes, tuple[TimedSegment, ...] | None, TimingSource]],
        ],
    ) -> tuple[SynthesisResult, tuple[TimedSegment, ...] | None, TimingSource]:
        """Failover chain shared by synthesize() and synthesize_timed().

        Quota reservation/refund semantics are identical on both paths;
        only the per-provider synthesis call differs.
        """
        failures: list[str] = []
        fell_back_from: list[str] = []
        chars = len(text)
        for candidate in self._candidate_voices(voice, pinned_provider):
            provider = self._providers[candidate.provider]
            if not provider.is_configured():
                failures.append(f"{provider.name}: not configured ({provider.config_hint()})")
                fell_back_from.append(provider.name)
                continue
            bucket, limit = provider.quota_bucket(candidate)
            if not self._ledger.try_reserve(bucket, limit, chars):
                failures.append(f"{provider.name}: free quota exhausted for this month")
                fell_back_from.append(provider.name)
                continue
            request = SynthesisRequest(
                text=text, voice=candidate, audio_format=audio_format, speed=speed
            )
            started = time.perf_counter()
            try:
                audio, segments, source = await synth(provider, request)
            except ProviderRejected:
                self._ledger.refund(bucket, chars)
                raise
            except (ProviderQuotaExhausted, ProviderUnavailable, ProviderError) as exc:
                self._ledger.refund(bucket, chars)
                failures.append(str(exc))
                fell_back_from.append(provider.name)
                continue
            latency_ms = (time.perf_counter() - started) * 1000.0
            result = SynthesisResult(
                audio=audio,
                audio_format=audio_format,
                provider=provider.name,
                voice_id=candidate.id,
                commercial_rights=candidate.commercial_rights,
                chars_billed=chars,
                latency_ms=latency_ms,
                fell_back_from=tuple(fell_back_from),
            )
            return result, segments, source
        raise RouterError(failures)

    async def synthesize(
        self,
        text: str,
        voice: Voice,
        audio_format: AudioFormat = AudioFormat.MP3,
        speed: float = 1.0,
        pinned_provider: str | None = None,
    ) -> SynthesisResult:
        async def plain(
            provider: Provider, request: SynthesisRequest
        ) -> tuple[bytes, tuple[TimedSegment, ...] | None, TimingSource]:
            return await provider.synthesize(request), None, TimingSource.ESTIMATED

        result, _segments, _source = await self._run_chain(
            text, voice, audio_format, speed, pinned_provider, plain
        )
        return result

    async def synthesize_timed(
        self,
        text: str,
        voice: Voice,
        audio_format: AudioFormat = AudioFormat.MP3,
        speed: float = 1.0,
        pinned_provider: str | None = None,
    ) -> TimedSynthesis:
        """Synthesize with subtitle segments.

        Providers exposing synthesize_timed (Edge sentence boundaries)
        yield PROVIDER_EXACT segments. Everyone else gets ESTIMATED
        segments: sentences allocated proportionally over the audio's
        real probed duration.
        """

        async def timed(
            provider: Provider, request: SynthesisRequest
        ) -> tuple[bytes, tuple[TimedSegment, ...] | None, TimingSource]:
            timed_fn = getattr(provider, "synthesize_timed", None)
            if timed_fn is not None:
                audio, segments = await timed_fn(request)
                return audio, tuple(segments), TimingSource.PROVIDER_EXACT
            return await provider.synthesize(request), None, TimingSource.ESTIMATED

        result, segments, source = await self._run_chain(
            text, voice, audio_format, speed, pinned_provider, timed
        )
        duration = probe_duration_seconds(result.audio, result.audio_format)
        if segments:
            normalized = tuple(normalize_segments(list(segments)))
            last_end = normalized[-1].end
            if duration is None or duration < last_end:
                duration = last_end
            return TimedSynthesis(
                result=result,
                segments=normalized,
                timing_source=source,
                duration_seconds=duration,
            )
        if duration is None:
            duration = estimate_duration_seconds(text, speed)
        allocated = allocate_timings(split_sentences(text), duration)
        return TimedSynthesis(
            result=result,
            segments=tuple(allocated),
            timing_source=TimingSource.ESTIMATED,
            duration_seconds=duration,
        )

    async def health(self) -> list[ProviderHealth]:
        result: list[ProviderHealth] = []
        for provider in self.providers_in_order():
            reachable, detail = await provider.health()
            bucket_limit: int | None = provider.monthly_free_chars
            bucket = provider.name
            if provider.name == "google":
                bucket, bucket_limit = "google-neural2", 1_000_000
            result.append(
                ProviderHealth(
                    provider=provider.name,
                    available=reachable and provider.is_configured(),
                    configured=provider.is_configured(),
                    detail=detail,
                    quota_used=self._ledger.used(bucket),
                    quota_limit=bucket_limit,
                )
            )
        return result

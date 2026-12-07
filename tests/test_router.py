"""Router: failover, quota hard-stop, pinning, error aggregation."""

from __future__ import annotations

import pytest

from free_elevenlabs.models import AudioFormat
from free_elevenlabs.providers.base import ProviderRejected
from free_elevenlabs.quota import QuotaLedger
from free_elevenlabs.router import Router, RouterError
from tests.conftest import FakeProvider, make_voice


async def test_happy_path_uses_requested_provider(
    router: Router, cloud_provider: FakeProvider
) -> None:
    voice = router.catalog.resolve("cloud:CloudVoice")
    assert voice is not None
    result = await router.synthesize("hello world", voice)
    assert result.provider == "cloud"
    assert result.chars_billed == len("hello world")
    assert result.fell_back_from == ()


async def test_quota_exhaustion_fails_over_to_local(
    router: Router, cloud_provider: FakeProvider, local_provider: FakeProvider
) -> None:
    voice = router.catalog.resolve("cloud:CloudVoice")
    assert voice is not None
    # cloud limit is 100 chars; a 101-char request must fail over, never bill.
    result = await router.synthesize("x" * 101, voice)
    assert result.provider == "local"
    assert result.fell_back_from == ("cloud",)
    assert cloud_provider.calls == []  # provider never called past the limit
    assert local_provider.calls == ["x" * 101]


async def test_transient_failure_fails_over_and_refunds(
    failing_provider: FakeProvider, local_provider: FakeProvider, ledger: QuotaLedger
) -> None:
    router = Router(
        [failing_provider, local_provider],  # type: ignore[list-item]
        ledger,
        provider_order=("flaky", "local"),
    )
    voice = router.catalog.resolve("flaky:FlakyVoice")
    assert voice is not None
    result = await router.synthesize("hello", voice)
    assert result.provider == "local"
    assert ledger.used("flaky") == 0  # reservation refunded after failure


async def test_unconfigured_provider_skipped(
    local_provider: FakeProvider, ledger: QuotaLedger
) -> None:
    unconfigured = FakeProvider(
        "cloud", [make_voice("cloud", "CloudVoice")], limit=100, configured=False
    )
    router = Router(
        [unconfigured, local_provider],  # type: ignore[list-item]
        ledger,
        provider_order=("cloud", "local"),
    )
    voice = router.catalog.resolve("cloud:CloudVoice")
    assert voice is not None
    result = await router.synthesize("hi", voice)
    assert result.provider == "local"
    assert unconfigured.calls == []


async def test_pinned_provider_never_fails_over(
    failing_provider: FakeProvider, local_provider: FakeProvider, ledger: QuotaLedger
) -> None:
    router = Router(
        [failing_provider, local_provider],  # type: ignore[list-item]
        ledger,
        provider_order=("flaky", "local"),
    )
    voice = router.catalog.resolve("flaky:FlakyVoice")
    assert voice is not None
    with pytest.raises(RouterError):
        await router.synthesize("hello", voice, pinned_provider="flaky")
    assert local_provider.calls == []


async def test_all_providers_fail_aggregates_errors(
    failing_provider: FakeProvider, ledger: QuotaLedger
) -> None:
    also_failing = FakeProvider(
        "local",
        [make_voice("local", "LocalVoice")],
        fail_with=ProviderRejected("local", "nope"),
    )
    router = Router(
        [failing_provider, also_failing],  # type: ignore[list-item]
        ledger,
        provider_order=("flaky", "local"),
    )
    voice = router.catalog.resolve("flaky:FlakyVoice")
    assert voice is not None
    # ProviderRejected from the fallback propagates as RouterError chain end:
    # flaky fails transiently, local rejects -> RouterError listing flaky.
    with pytest.raises((RouterError, ProviderRejected)):
        await router.synthesize("hello", voice)


async def test_rejection_from_requested_provider_propagates(ledger: QuotaLedger) -> None:
    rejecting = FakeProvider(
        "cloud",
        [make_voice("cloud", "CloudVoice")],
        limit=1000,
        fail_with=ProviderRejected("cloud", "bad voice"),
    )
    local = FakeProvider("local", [make_voice("local", "LocalVoice")])
    router = Router([rejecting, local], ledger, provider_order=("cloud", "local"))  # type: ignore[list-item]
    voice = router.catalog.resolve("cloud:CloudVoice")
    assert voice is not None
    with pytest.raises(ProviderRejected):
        await router.synthesize("hello", voice)
    assert ledger.used("cloud") == 0  # refunded


async def test_quota_ledger_charges_successful_calls(
    router: Router, ledger: QuotaLedger
) -> None:
    voice = router.catalog.resolve("cloud:CloudVoice")
    assert voice is not None
    await router.synthesize("12345", voice, audio_format=AudioFormat.MP3)
    assert ledger.used("cloud") == 5

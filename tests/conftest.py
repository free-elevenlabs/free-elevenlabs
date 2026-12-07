"""Shared test fixtures: fake providers and a wired router."""

from __future__ import annotations

from pathlib import Path

import pytest

from free_elevenlabs.models import AudioFormat, CommercialRights, SynthesisRequest, Voice
from free_elevenlabs.providers.base import ProviderTransient
from free_elevenlabs.quota import QuotaLedger
from free_elevenlabs.router import Router


class FakeProvider:
    """In-memory provider double with controllable failure modes."""

    def __init__(
        self,
        name: str,
        voices: list[Voice],
        limit: int | None = None,
        configured: bool = True,
        fail_with: Exception | None = None,
    ) -> None:
        self.name = name
        self.monthly_free_chars = limit
        self.native_formats = frozenset({AudioFormat.MP3})
        self._voices = voices
        self._configured = configured
        self._fail_with = fail_with
        self.calls: list[str] = []

    def quota_bucket(self, voice: Voice) -> tuple[str, int | None]:
        return (self.name, self.monthly_free_chars)

    def is_configured(self) -> bool:
        return self._configured

    def config_hint(self) -> str:
        return f"set {self.name.upper()}_KEY"

    def voices(self) -> list[Voice]:
        return list(self._voices)

    async def synthesize(self, request: SynthesisRequest) -> bytes:
        self.calls.append(request.text)
        if self._fail_with is not None:
            raise self._fail_with
        return b"FAKE-AUDIO:" + request.text.encode("utf-8")[:16]

    async def health(self) -> tuple[bool, str]:
        return (self._configured, "fake health")


def make_voice(provider: str, name: str, language: str = "en-US", tier: int = 1) -> Voice:
    return Voice(
        id=f"{provider}:{name}",
        provider=provider,
        provider_voice=name,
        language=language,
        gender="female",
        name=name,
        commercial_rights=CommercialRights.ALLOWED,
        quality_tier=tier,
    )


@pytest.fixture()
def ledger(tmp_path: Path) -> QuotaLedger:
    return QuotaLedger(tmp_path / "quota.json")


@pytest.fixture()
def cloud_provider() -> FakeProvider:
    return FakeProvider("cloud", [make_voice("cloud", "CloudVoice", tier=1)], limit=100)


@pytest.fixture()
def local_provider() -> FakeProvider:
    return FakeProvider("local", [make_voice("local", "LocalVoice", tier=3)], limit=None)


@pytest.fixture()
def router(cloud_provider: FakeProvider, local_provider: FakeProvider, ledger: QuotaLedger) -> Router:
    return Router(
        [cloud_provider, local_provider],  # type: ignore[list-item]
        ledger,
        provider_order=("cloud", "local"),
    )


@pytest.fixture()
def failing_provider() -> FakeProvider:
    return FakeProvider(
        "flaky",
        [make_voice("flaky", "FlakyVoice", tier=0)],
        limit=1000,
        fail_with=ProviderTransient("flaky", "boom"),
    )

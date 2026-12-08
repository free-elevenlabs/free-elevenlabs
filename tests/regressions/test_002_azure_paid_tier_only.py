"""Regression 002: Azure F0 voices were labeled commercial-cleared.

Bug: Azure voices carried ``allowed_with_disclosure`` ("commercial use
allowed"), but Microsoft's Product Terms grant commercial use of prebuilt
neural voice output to paid-tier (S0) customers only ("For Customers of
the paid tier TTS Service only, Customer may use the audio output of
prebuilt neural voices generated using the TTS Service, including for
commercial purposes" — Microsoft Product Terms, Azure, Foundry Tools and
Content Safety, Text-to-Speech Services). The F0 free tier this router
uses carries no express commercial-use permission, so the label
overclaimed what users may ship.

Fix: Azure voices carry ``paid_tier_only``; README, FAQ, and
docs/commercial-rights.md state the S0-only grant and the F0 billing
behavior (rejection past the allowance, not automatic billing).

Source verified 2026-12-08:
https://www.microsoft.com/licensing/terms/productoffering/MicrosoftAzure/MCA
"""

from __future__ import annotations

from free_elevenlabs.models import CommercialRights
from free_elevenlabs.providers.azure import AzureProvider


def test_azure_voices_are_paid_tier_only() -> None:
    provider = AzureProvider(speech_key="test-key")
    voices = provider.voices()
    assert voices, "Azure catalog must not be empty"
    for voice in voices:
        assert voice.commercial_rights is CommercialRights.PAID_TIER_ONLY, (
            f"{voice.id}: F0 output has no express commercial-use grant; "
            f"label must be paid_tier_only, got {voice.commercial_rights.value}"
        )
        assert "paid-tier (S0)" in voice.description


def test_paid_tier_only_header_value() -> None:
    # The X-FreeElevenLabs-Commercial-Rights header carries this value;
    # pin it so downstream policy checks cannot silently break.
    assert CommercialRights.PAID_TIER_ONLY.value == "paid_tier_only"

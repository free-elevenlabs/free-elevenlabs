"""Application factory: build a Router from Settings."""

from __future__ import annotations

from free_elevenlabs.config import Settings
from free_elevenlabs.providers.azure import AzureProvider
from free_elevenlabs.providers.base import Provider
from free_elevenlabs.providers.edge import EdgeProvider
from free_elevenlabs.providers.google import GoogleProvider
from free_elevenlabs.providers.kokoro import KokoroProvider
from free_elevenlabs.providers.piper import PiperProvider
from free_elevenlabs.quota import QuotaLedger
from free_elevenlabs.router import Router


def build_providers(settings: Settings) -> list[Provider]:
    return [
        GoogleProvider(api_key=settings.google_api_key),
        AzureProvider(speech_key=settings.azure_speech_key, region=settings.azure_speech_region),
        EdgeProvider(),
        KokoroProvider(model_dir=settings.model_dir),
        PiperProvider(model_dir=settings.model_dir),
    ]


def build_router(settings: Settings) -> Router:
    ledger = QuotaLedger(settings.quota_file)
    return Router(build_providers(settings), ledger, provider_order=settings.provider_order)

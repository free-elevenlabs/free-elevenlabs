"""Provider contract tests with mocked transports (Google, Azure, Edge)."""

from __future__ import annotations

import base64
import json
from typing import Any

import httpx
import pytest

from free_elevenlabs.models import AudioFormat, SynthesisRequest
from free_elevenlabs.providers.azure import AzureProvider
from free_elevenlabs.providers.base import (
    ProviderQuotaExhausted,
    ProviderRejected,
    ProviderTransient,
    ProviderUnavailable,
)
from free_elevenlabs.providers.google import GoogleProvider


def _google_voice(provider: GoogleProvider, voice_id: str) -> Any:
    for voice in provider.voices():
        if voice.id == voice_id:
            return voice
    raise AssertionError(voice_id)


def _azure_voice(provider: AzureProvider, voice_id: str) -> Any:
    for voice in provider.voices():
        if voice.id == voice_id:
            return voice
    raise AssertionError(voice_id)


async def test_google_synthesize_happy_path() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["api_key_header"] = request.headers.get("x-goog-api-key")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"audioContent": base64.b64encode(b"MP3DATA").decode()})

    provider = GoogleProvider(api_key="test-key", transport=httpx.MockTransport(handler))
    voice = _google_voice(provider, "google:en-US-Neural2-F")
    audio = await provider.synthesize(SynthesisRequest(text="hello", voice=voice))
    assert audio == b"MP3DATA"
    assert seen["api_key_header"] == "test-key"
    assert seen["body"]["input"]["text"] == "hello"
    assert seen["body"]["voice"]["name"] == "en-US-Neural2-F"
    assert seen["body"]["audioConfig"]["audioEncoding"] == "MP3"


async def test_google_quota_bucket_per_family() -> None:
    provider = GoogleProvider(api_key="k")
    neural = _google_voice(provider, "google:en-US-Neural2-F")
    standard = _google_voice(provider, "google:en-US-Wavenet-F")
    assert provider.quota_bucket(neural) == ("google-neural2", 1_000_000)
    assert provider.quota_bucket(standard) == ("google-standard", 4_000_000)


async def test_google_429_maps_to_quota_exhausted() -> None:
    provider = GoogleProvider(
        api_key="k", transport=httpx.MockTransport(lambda r: httpx.Response(429, text="slow down"))
    )
    voice = _google_voice(provider, "google:en-US-Neural2-F")
    with pytest.raises(ProviderQuotaExhausted):
        await provider.synthesize(SynthesisRequest(text="hi", voice=voice))


async def test_google_400_maps_to_rejected() -> None:
    provider = GoogleProvider(
        api_key="k", transport=httpx.MockTransport(lambda r: httpx.Response(400, text="bad"))
    )
    voice = _google_voice(provider, "google:en-US-Neural2-F")
    with pytest.raises(ProviderRejected):
        await provider.synthesize(SynthesisRequest(text="hi", voice=voice))


async def test_google_500_maps_to_transient() -> None:
    provider = GoogleProvider(
        api_key="k", transport=httpx.MockTransport(lambda r: httpx.Response(500, text="oops"))
    )
    voice = _google_voice(provider, "google:en-US-Neural2-F")
    with pytest.raises(ProviderTransient):
        await provider.synthesize(SynthesisRequest(text="hi", voice=voice))


async def test_google_unconfigured_raises_unavailable() -> None:
    provider = GoogleProvider(api_key="")
    voice = _google_voice(provider, "google:en-US-Neural2-F")
    with pytest.raises(ProviderUnavailable):
        await provider.synthesize(SynthesisRequest(text="hi", voice=voice))


async def test_google_long_text_is_chunked() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"audioContent": base64.b64encode(b"X").decode()})

    provider = GoogleProvider(api_key="k", transport=httpx.MockTransport(handler))
    voice = _google_voice(provider, "google:en-US-Neural2-F")
    text = " ".join(["Sentence number %d is here." % i for i in range(400)])
    audio = await provider.synthesize(SynthesisRequest(text=text, voice=voice))
    assert calls > 1
    assert len(audio) == calls  # one byte per chunk, concatenated


async def test_azure_synthesize_sends_escaped_ssml() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("ocp-apim-subscription-key")
        seen["format"] = request.headers.get("x-microsoft-outputformat")
        seen["body"] = request.content.decode("utf-8")
        return httpx.Response(200, content=b"AZUREMP3")

    provider = AzureProvider(
        speech_key="azure-key", region="westeurope", transport=httpx.MockTransport(handler)
    )
    voice = _azure_voice(provider, "azure:en-US-JennyNeural")
    hostile = 'Hi <audio src="https://evil.example/x.mp3"/> & <break time="10s"/> there'
    audio = await provider.synthesize(SynthesisRequest(text=hostile, voice=voice))
    assert audio == b"AZUREMP3"
    assert seen["key"] == "azure-key"
    assert "westeurope.tts.speech.microsoft.com" in seen["url"]
    # Injection attempt must arrive escaped, never as live SSML elements.
    assert "&lt;audio" in seen["body"]
    assert '<audio src=' not in seen["body"]
    assert "&amp;" in seen["body"]


async def test_azure_429_maps_to_quota_exhausted() -> None:
    provider = AzureProvider(
        speech_key="k", transport=httpx.MockTransport(lambda r: httpx.Response(429, text="quota"))
    )
    voice = _azure_voice(provider, "azure:en-US-JennyNeural")
    with pytest.raises(ProviderQuotaExhausted):
        await provider.synthesize(SynthesisRequest(text="hi", voice=voice))


async def test_azure_wav_format_header() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["format"] = request.headers.get("x-microsoft-outputformat")
        return httpx.Response(200, content=b"RIFF....")

    provider = AzureProvider(speech_key="k", transport=httpx.MockTransport(handler))
    voice = _azure_voice(provider, "azure:en-US-JennyNeural")
    await provider.synthesize(
        SynthesisRequest(text="hi", voice=voice, audio_format=AudioFormat.WAV)
    )
    assert seen["format"] == "riff-24khz-16bit-mono-pcm"


def test_catalog_headline_math() -> None:
    from free_elevenlabs.catalog import (
        chars_to_hours,
        headline_premium_chars,
        headline_total_chars,
    )

    assert headline_premium_chars() == 1_500_000
    assert headline_total_chars() == 5_500_000
    assert round(chars_to_hours(5_500_000)) == 122

"""Google Cloud Text-to-Speech provider (BYOK).

Free allowances (published, recurring monthly; verified 2026-12-08 against
cloud.google.com/text-to-speech/pricing): Neural2 1,000,000 chars/mo,
Chirp 3 HD 1,000,000, Studio 1,000,000, Standard/WaveNet 4,000,000.
Billing must be enabled on the user's Google Cloud project and overage is
charged automatically — the quota ledger hard-stop exists precisely so this
provider is never called past the free allowance.
"""

from __future__ import annotations

import base64

import httpx

from free_elevenlabs.audio import chunk_text, concat_mp3, concat_wav, ensure_format
from free_elevenlabs.httpclient import make_client
from free_elevenlabs.models import AudioFormat, CommercialRights, SynthesisRequest, Voice
from free_elevenlabs.providers.base import (
    ProviderQuotaExhausted,
    ProviderRejected,
    ProviderTransient,
    ProviderUnavailable,
)

_API_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
_MAX_BYTES_PER_REQUEST = 4500  # API limit is 5000 bytes; keep headroom

# (voice, language, gender, family)
_CURATED: list[tuple[str, str, str, str]] = [
    ("en-US-Neural2-F", "en-US", "female", "neural2"),
    ("en-US-Neural2-D", "en-US", "male", "neural2"),
    ("en-US-Neural2-C", "en-US", "female", "neural2"),
    ("en-US-Neural2-A", "en-US", "male", "neural2"),
    ("en-GB-Neural2-B", "en-GB", "male", "neural2"),
    ("en-GB-Neural2-F", "en-GB", "female", "neural2"),
    ("en-US-Chirp3-HD-Aoede", "en-US", "female", "chirp3hd"),
    ("en-US-Chirp3-HD-Charon", "en-US", "male", "chirp3hd"),
    ("en-US-Wavenet-F", "en-US", "female", "standard"),
    ("en-US-Wavenet-D", "en-US", "male", "standard"),
    ("de-DE-Neural2-F", "de-DE", "female", "neural2"),
    ("fr-FR-Neural2-A", "fr-FR", "female", "neural2"),
    ("es-ES-Neural2-F", "es-ES", "female", "neural2"),
    ("pt-BR-Neural2-A", "pt-BR", "female", "neural2"),
    ("ja-JP-Neural2-B", "ja-JP", "female", "neural2"),
    ("ko-KR-Neural2-A", "ko-KR", "female", "neural2"),
    ("hi-IN-Neural2-A", "hi-IN", "female", "neural2"),
    ("vi-VN-Neural2-A", "vi-VN", "female", "neural2"),
]

_FAMILY_LIMITS: dict[str, int] = {
    "neural2": 1_000_000,
    "chirp3hd": 1_000_000,
    "standard": 4_000_000,
}

_FAMILY_TIERS: dict[str, int] = {"chirp3hd": 0, "neural2": 1, "standard": 3}

_ENCODING: dict[AudioFormat, str] = {
    AudioFormat.MP3: "MP3",
    AudioFormat.WAV: "LINEAR16",
    AudioFormat.OPUS: "OGG_OPUS",
}


def _family_of(voice: Voice) -> str:
    name = voice.provider_voice
    if "Chirp3-HD" in name:
        return "chirp3hd"
    if "Neural2" in name or "Polyglot" in name:
        return "neural2"
    return "standard"


class GoogleProvider:
    name = "google"
    monthly_free_chars: int | None = 1_000_000
    native_formats = frozenset({AudioFormat.MP3, AudioFormat.WAV, AudioFormat.OPUS})

    def __init__(self, api_key: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._api_key = api_key
        self._transport = transport

    def quota_bucket(self, voice: Voice) -> tuple[str, int | None]:
        family = _family_of(voice)
        return (f"google-{family}", _FAMILY_LIMITS[family])

    def is_configured(self) -> bool:
        return bool(self._api_key)

    def config_hint(self) -> str:
        return "Set GOOGLE_TTS_API_KEY (free tier: 1M Neural2 + 4M Standard/WaveNet chars/mo)."

    def voices(self) -> list[Voice]:
        result: list[Voice] = []
        for voice, language, gender, family in _CURATED:
            result.append(
                Voice(
                    id=f"google:{voice}",
                    provider=self.name,
                    provider_voice=voice,
                    language=language,
                    gender=gender,
                    name=f"{voice} (Google)",
                    commercial_rights=CommercialRights.ALLOWED,
                    quality_tier=_FAMILY_TIERS[family],
                    description=f"Google Cloud TTS {family} voice; commercial use allowed under Google Cloud terms.",
                )
            )
        return result

    async def _synthesize_chunk(
        self, client: httpx.AsyncClient, text: str, request: SynthesisRequest
    ) -> bytes:
        encoding = _ENCODING.get(request.audio_format, "MP3")
        payload = {
            "input": {"text": text},
            "voice": {
                "languageCode": request.voice.language,
                "name": request.voice.provider_voice,
            },
            "audioConfig": {
                "audioEncoding": encoding,
                "speakingRate": max(0.25, min(4.0, request.speed)),
            },
        }
        try:
            response = await client.post(
                _API_URL,
                json=payload,
                headers={"X-Goog-Api-Key": self._api_key, "Content-Type": "application/json"},
            )
        except httpx.HTTPError as exc:
            raise ProviderTransient(self.name, f"network error: {exc}") from exc
        if response.status_code == 429:
            raise ProviderQuotaExhausted(self.name, "Google returned 429 (quota/rate limit)")
        if response.status_code in (400, 403, 404):
            raise ProviderRejected(
                self.name, f"Google rejected request ({response.status_code}): {response.text[:200]}"
            )
        if response.status_code >= 500:
            raise ProviderTransient(self.name, f"Google server error {response.status_code}")
        try:
            audio_b64 = response.json()["audioContent"]
            return base64.b64decode(audio_b64)
        except (KeyError, ValueError, TypeError) as exc:
            raise ProviderTransient(self.name, "malformed Google response") from exc

    async def synthesize(self, request: SynthesisRequest) -> bytes:
        if not self.is_configured():
            raise ProviderUnavailable(self.name, self.config_hint())
        target = request.audio_format if request.audio_format in self.native_formats else AudioFormat.MP3
        effective = SynthesisRequest(
            text=request.text,
            voice=request.voice,
            audio_format=target,
            speed=request.speed,
            ssml=request.ssml,
        )
        chunks = chunk_text(request.text, _MAX_BYTES_PER_REQUEST)
        async with make_client(timeout=60.0, transport=self._transport) as client:
            parts = [await self._synthesize_chunk(client, chunk, effective) for chunk in chunks]
        if target is AudioFormat.WAV:
            joined = concat_wav(parts)
        elif target is AudioFormat.MP3:
            joined = concat_mp3(parts)
        else:
            joined = parts[0] if len(parts) == 1 else concat_mp3(parts)
        return ensure_format(joined, target, request.audio_format)

    async def health(self) -> tuple[bool, str]:
        if not self.is_configured():
            return (False, self.config_hint())
        return (True, "API key set (quota checked per request by the ledger)")

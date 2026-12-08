"""Azure AI Speech provider (BYOK).

Free allowance (published; verified 2026-12-08 against
azure.microsoft.com/pricing/details/speech): F0 tier includes 500,000
neural characters/month. Commercial rights: Microsoft's Product Terms
grant commercial use of prebuilt neural voice output to paid-tier (S0)
customers only ("For Customers of the paid tier TTS Service only..."),
so F0 free-tier output carries no express commercial-use permission —
hence PAID_TIER_ONLY. Past the F0 allowance Azure rejects/throttles
requests (HTTP 429) rather than billing; the router's hard stop still
applies so failover stays predictable.
"""

from __future__ import annotations

import httpx

from free_elevenlabs.audio import chunk_text, concat_mp3, concat_wav, ensure_format, wrap_ssml
from free_elevenlabs.httpclient import make_client
from free_elevenlabs.models import AudioFormat, CommercialRights, SynthesisRequest, Voice
from free_elevenlabs.providers.base import (
    ProviderQuotaExhausted,
    ProviderRejected,
    ProviderTransient,
    ProviderUnavailable,
)

_MAX_CHARS_PER_REQUEST = 3000

_OUTPUT_FORMATS: dict[AudioFormat, str] = {
    AudioFormat.MP3: "audio-24khz-48kbitrate-mono-mp3",
    AudioFormat.WAV: "riff-24khz-16bit-mono-pcm",
    AudioFormat.OPUS: "ogg-24khz-16bit-mono-opus",
}

# (voice, language, gender)
_CURATED: list[tuple[str, str, str]] = [
    ("en-US-JennyNeural", "en-US", "female"),
    ("en-US-GuyNeural", "en-US", "male"),
    ("en-US-AriaNeural", "en-US", "female"),
    ("en-US-DavisNeural", "en-US", "male"),
    ("en-GB-SoniaNeural", "en-GB", "female"),
    ("en-GB-RyanNeural", "en-GB", "male"),
    ("en-AU-NatashaNeural", "en-AU", "female"),
    ("de-DE-KatjaNeural", "de-DE", "female"),
    ("fr-FR-DeniseNeural", "fr-FR", "female"),
    ("es-ES-ElviraNeural", "es-ES", "female"),
    ("pt-BR-FranciscaNeural", "pt-BR", "female"),
    ("ja-JP-NanamiNeural", "ja-JP", "female"),
    ("ko-KR-SunHiNeural", "ko-KR", "female"),
    ("zh-CN-XiaoxiaoNeural", "zh-CN", "female"),
    ("hi-IN-SwaraNeural", "hi-IN", "female"),
    ("vi-VN-HoaiMyNeural", "vi-VN", "female"),
]


class AzureProvider:
    name = "azure"
    monthly_free_chars: int | None = 500_000
    native_formats = frozenset({AudioFormat.MP3, AudioFormat.WAV, AudioFormat.OPUS})

    def __init__(
        self,
        speech_key: str,
        region: str = "eastus",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._key = speech_key
        self._region = region
        self._transport = transport

    def quota_bucket(self, voice: Voice) -> tuple[str, int | None]:
        return (self.name, self.monthly_free_chars)

    def is_configured(self) -> bool:
        return bool(self._key)

    def config_hint(self) -> str:
        return "Set AZURE_SPEECH_KEY + AZURE_SPEECH_REGION (F0 free tier: 500k neural chars/mo)."

    def voices(self) -> list[Voice]:
        return [
            Voice(
                id=f"azure:{voice}",
                provider=self.name,
                provider_voice=voice,
                language=language,
                gender=gender,
                name=f"{voice} (Azure)",
                commercial_rights=CommercialRights.PAID_TIER_ONLY,
                quality_tier=1,
                description="Azure neural voice; Microsoft grants commercial use of prebuilt neural output to paid-tier (S0) customers only — F0 free-tier output has no express commercial-use permission.",
            )
            for voice, language, gender in _CURATED
        ]

    async def _synthesize_chunk(
        self, client: httpx.AsyncClient, text: str, request: SynthesisRequest, target: AudioFormat
    ) -> bytes:
        rate_percent = int(round((request.speed - 1.0) * 100))
        rate_percent = max(-50, min(100, rate_percent))
        ssml = wrap_ssml(text, request.voice.provider_voice, request.voice.language, rate_percent)
        url = f"https://{self._region}.tts.speech.microsoft.com/cognitiveservices/v1"
        try:
            response = await client.post(
                url,
                content=ssml.encode("utf-8"),
                headers={
                    "Ocp-Apim-Subscription-Key": self._key,
                    "Content-Type": "application/ssml+xml",
                    "X-Microsoft-OutputFormat": _OUTPUT_FORMATS[target],
                    "User-Agent": "free-elevenlabs",
                },
            )
        except httpx.HTTPError as exc:
            raise ProviderTransient(self.name, f"network error: {exc}") from exc
        if response.status_code == 429:
            raise ProviderQuotaExhausted(self.name, "Azure returned 429 (quota/rate limit)")
        if response.status_code in (400, 401, 403):
            raise ProviderRejected(
                self.name, f"Azure rejected request ({response.status_code}): {response.text[:200]}"
            )
        if response.status_code >= 500:
            raise ProviderTransient(self.name, f"Azure server error {response.status_code}")
        if not response.content:
            raise ProviderTransient(self.name, "Azure returned empty audio")
        return response.content

    async def synthesize(self, request: SynthesisRequest) -> bytes:
        if not self.is_configured():
            raise ProviderUnavailable(self.name, self.config_hint())
        target = request.audio_format if request.audio_format in self.native_formats else AudioFormat.MP3
        chunks = chunk_text(request.text, _MAX_CHARS_PER_REQUEST)
        async with make_client(timeout=60.0, transport=self._transport) as client:
            parts = [
                await self._synthesize_chunk(client, chunk, request, target) for chunk in chunks
            ]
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
        return (True, f"key set for region {self._region} (quota checked per request)")

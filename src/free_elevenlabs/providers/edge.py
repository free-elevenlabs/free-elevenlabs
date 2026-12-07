"""Microsoft Edge TTS provider (via the edge-tts package).

Edge TTS reaches the same neural voices as the Edge browser's read-aloud
feature. It needs no key and has no documented cap, but it is an unofficial
endpoint, not a supported Microsoft API — output is therefore labeled
UNOFFICIAL_UNCLEAR for commercial rights, and this provider is one adapter
among many, never the sole supply.
"""

from __future__ import annotations

import os
from typing import Any

from free_elevenlabs.audio import chunk_text, concat_mp3, ensure_format, probe_duration_seconds
from free_elevenlabs.models import (
    AudioFormat,
    CommercialRights,
    SynthesisRequest,
    TimedSegment,
    Voice,
)
from free_elevenlabs.providers.base import ProviderTransient
from free_elevenlabs.subtitles import offset_segments

# Curated subset of Edge voices (200+ exist; edge-tts can list them all).
# quality_tier 2: neural quality, below keyed hyperscaler tiers only because
# the endpoint is unofficial.
_CURATED: list[tuple[str, str, str, str]] = [
    # (voice, language, gender, display name)
    ("en-US-AriaNeural", "en-US", "female", "Aria"),
    ("en-US-GuyNeural", "en-US", "male", "Guy"),
    ("en-US-JennyNeural", "en-US", "female", "Jenny"),
    ("en-US-ChristopherNeural", "en-US", "male", "Christopher"),
    ("en-GB-SoniaNeural", "en-GB", "female", "Sonia"),
    ("en-GB-RyanNeural", "en-GB", "male", "Ryan"),
    ("en-AU-NatashaNeural", "en-AU", "female", "Natasha"),
    ("de-DE-KatjaNeural", "de-DE", "female", "Katja"),
    ("de-DE-ConradNeural", "de-DE", "male", "Conrad"),
    ("fr-FR-DeniseNeural", "fr-FR", "female", "Denise"),
    ("fr-FR-HenriNeural", "fr-FR", "male", "Henri"),
    ("es-ES-ElviraNeural", "es-ES", "female", "Elvira"),
    ("es-MX-DaliaNeural", "es-MX", "female", "Dalia"),
    ("pt-BR-FranciscaNeural", "pt-BR", "female", "Francisca"),
    ("it-IT-ElsaNeural", "it-IT", "female", "Elsa"),
    ("ja-JP-NanamiNeural", "ja-JP", "female", "Nanami"),
    ("ko-KR-SunHiNeural", "ko-KR", "female", "SunHi"),
    ("zh-CN-XiaoxiaoNeural", "zh-CN", "female", "Xiaoxiao"),
    ("hi-IN-SwaraNeural", "hi-IN", "female", "Swara"),
    ("vi-VN-HoaiMyNeural", "vi-VN", "female", "HoaiMy"),
    ("vi-VN-NamMinhNeural", "vi-VN", "male", "NamMinh"),
    ("id-ID-GadisNeural", "id-ID", "female", "Gadis"),
    ("ru-RU-SvetlanaNeural", "ru-RU", "female", "Svetlana"),
    ("ar-EG-SalmaNeural", "ar-EG", "female", "Salma"),
]

_MAX_CHARS_PER_REQUEST = 2000


class EdgeProvider:
    name = "edge"
    monthly_free_chars: int | None = None
    native_formats = frozenset({AudioFormat.MP3})

    def quota_bucket(self, voice: Voice) -> tuple[str, int | None]:
        return (self.name, self.monthly_free_chars)

    def is_configured(self) -> bool:
        import importlib.util

        return importlib.util.find_spec("edge_tts") is not None

    def config_hint(self) -> str:
        return "No key needed. Works out of the box (unofficial Microsoft endpoint)."

    def voices(self) -> list[Voice]:
        return [
            Voice(
                id=f"edge:{voice}",
                provider=self.name,
                provider_voice=voice,
                language=language,
                gender=gender,
                name=f"{display} (Edge)",
                commercial_rights=CommercialRights.UNOFFICIAL_UNCLEAR,
                quality_tier=2,
                description="Microsoft Edge neural voice via unofficial endpoint; no key required.",
            )
            for voice, language, gender, display in _CURATED
        ]

    @staticmethod
    def _proxy() -> str | None:
        for var in ("FREE_ELEVENLABS_EDGE_PROXY", "HTTPS_PROXY", "https_proxy"):
            value = os.environ.get(var, "").strip()
            if value:
                return value
        return None

    @staticmethod
    def _ssl_context() -> Any:
        import ssl

        # Respect SSL_CERT_FILE (corporate / MITM-proxy CA bundles) while
        # keeping certificate verification on.
        ca_file = os.environ.get("SSL_CERT_FILE", "").strip()
        return ssl.create_default_context(cafile=ca_file or None)

    @staticmethod
    def _parse_boundary_metadata(payload: str) -> list[TimedSegment]:
        """SentenceBoundary events from an audio.metadata message.

        Offsets/durations are 100-nanosecond ticks from chunk start.
        """
        import json
        from typing import cast

        segments: list[TimedSegment] = []
        try:
            data = cast("dict[str, Any]", json.loads(payload))
        except (ValueError, TypeError):
            return segments
        metadata = cast("list[dict[str, Any]]", data.get("Metadata", []))
        for item in metadata:
            if item.get("Type") != "SentenceBoundary":
                continue
            inner = cast("dict[str, Any]", item.get("Data", {}))
            text_obj = cast(
                "dict[str, Any]", inner.get("text") or inner.get("Text") or {}
            )
            text_value = str(text_obj.get("Text", ""))
            offset = float(inner.get("Offset", 0)) / 10_000_000
            duration = float(inner.get("Duration", 0)) / 10_000_000
            if text_value:
                segments.append(
                    TimedSegment(start=offset, end=offset + duration, text=text_value)
                )
        return segments

    async def _synthesize_chunk_ws(
        self, text: str, voice: str, rate: str
    ) -> tuple[bytes, list[TimedSegment]]:
        """Edge protocol over the `websockets` library.

        edge-tts's own transport (aiohttp) cannot complete a WebSocket
        upgrade through some HTTP proxies; `websockets` can. We reuse
        edge-tts's DRM token generation and SSML builder, and implement
        only the transport.
        """
        import websockets
        from edge_tts.config import TTSConfig
        from edge_tts.constants import SEC_MS_GEC_VERSION, WSS_HEADERS, WSS_URL
        from edge_tts.drm import DRM
        from edge_tts.protocol import (
            connect_id,
            date_to_string,
            mkssml,
            ssml_headers_plus_data,
        )

        config = TTSConfig(
            voice=voice, rate=rate, volume="+0%", pitch="+0Hz", boundary="SentenceBoundary"
        )
        url = (
            f"{WSS_URL}&ConnectionId={connect_id()}"
            f"&Sec-MS-GEC={DRM.generate_sec_ms_gec()}"
            f"&Sec-MS-GEC-Version={SEC_MS_GEC_VERSION}"
        )
        managed = {
            "sec-websocket-version",
            "sec-websocket-key",
            "sec-websocket-extensions",
            "connection",
            "upgrade",
            "host",
        }
        headers = {
            k: v
            for k, v in DRM.headers_with_muid(dict(WSS_HEADERS)).items()
            if k.lower() not in managed
        }
        audio_parts: list[bytes] = []
        segments: list[TimedSegment] = []
        async with websockets.connect(
            url,
            proxy=self._proxy(),
            ssl=self._ssl_context(),
            additional_headers=headers,
            max_size=16 * 1024 * 1024,
        ) as websocket:
            await websocket.send(
                f"X-Timestamp:{date_to_string()}\r\n"
                "Content-Type:application/json; charset=utf-8\r\n"
                "Path:speech.config\r\n\r\n"
                '{"context":{"synthesis":{"audio":{"metadataoptions":{'
                '"sentenceBoundaryEnabled":"true","wordBoundaryEnabled":"false"'
                "},"
                '"outputFormat":"audio-24khz-48kbitrate-mono-mp3"'
                "}}}}\r\n"
            )
            await websocket.send(
                ssml_headers_plus_data(connect_id(), date_to_string(), mkssml(config, text))
            )
            async for message in websocket:
                if isinstance(message, str):
                    header_end = message.find("\r\n\r\n")
                    header_block = message[:header_end] if header_end >= 0 else message
                    if "Path:turn.end" in header_block:
                        break
                    if "Path:audio.metadata" in header_block and header_end >= 0:
                        segments.extend(
                            self._parse_boundary_metadata(message[header_end + 4 :])
                        )
                else:
                    if len(message) < 2:
                        continue
                    header_len = int.from_bytes(message[:2], "big")
                    audio_parts.append(message[2 + header_len :])
        if not audio_parts:
            raise ProviderTransient(self.name, "Edge TTS returned no audio")
        return concat_mp3(audio_parts), segments

    async def _synthesize_chunk_aiohttp(
        self, text: str, voice: str, rate: str
    ) -> tuple[bytes, list[TimedSegment]]:
        import edge_tts

        communicate = edge_tts.Communicate(text, voice, rate=rate, proxy=self._proxy())
        parts: list[bytes] = []
        segments: list[TimedSegment] = []
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                data = chunk.get("data")
                if data:
                    parts.append(bytes(data))
            elif chunk["type"] == "SentenceBoundary":
                offset = float(chunk.get("offset", 0)) / 10_000_000
                duration = float(chunk.get("duration", 0)) / 10_000_000
                text_value = str(chunk.get("text", ""))
                if text_value:
                    segments.append(
                        TimedSegment(start=offset, end=offset + duration, text=text_value)
                    )
        if not parts:
            raise ProviderTransient(self.name, "Edge TTS returned no audio")
        return concat_mp3(parts), segments

    async def _synthesize_chunk(
        self, text: str, voice: str, rate: str
    ) -> tuple[bytes, list[TimedSegment]]:
        try:
            return await self._synthesize_chunk_ws(text, voice, rate)
        except ProviderTransient:
            raise
        except Exception as ws_exc:
            try:
                return await self._synthesize_chunk_aiohttp(text, voice, rate)
            except Exception as aio_exc:
                raise ProviderTransient(
                    self.name, f"Edge TTS failed (websockets: {ws_exc}; aiohttp: {aio_exc})"
                ) from aio_exc

    @staticmethod
    def _rate(request: SynthesisRequest) -> str:
        rate_percent = int(round((request.speed - 1.0) * 100))
        rate_percent = max(-50, min(100, rate_percent))
        return f"{rate_percent:+d}%"

    async def synthesize(self, request: SynthesisRequest) -> bytes:
        audio, _segments = await self.synthesize_timed(request)
        return audio

    async def synthesize_timed(
        self, request: SynthesisRequest
    ) -> tuple[bytes, list[TimedSegment]]:
        rate = self._rate(request)
        try:
            chunks = chunk_text(request.text, _MAX_CHARS_PER_REQUEST)
            parts: list[bytes] = []
            segments: list[TimedSegment] = []
            offset = 0.0
            for chunk in chunks:
                audio, chunk_segments = await self._synthesize_chunk(
                    chunk, request.voice.provider_voice, rate
                )
                parts.append(audio)
                segments.extend(offset_segments(chunk_segments, offset))
                chunk_end = (
                    chunk_segments[-1].end
                    if chunk_segments
                    else (probe_duration_seconds(audio, AudioFormat.MP3) or 0.0)
                )
                offset += chunk_end
        except ProviderTransient:
            raise
        except Exception as exc:  # edge-tts raises assorted network errors
            raise ProviderTransient(self.name, f"Edge TTS failed: {exc}") from exc
        joined = ensure_format(concat_mp3(parts), AudioFormat.MP3, request.audio_format)
        return joined, segments

    async def health(self) -> tuple[bool, str]:
        if not self.is_configured():
            return (False, "edge-tts package not installed")
        return (True, "edge-tts installed; endpoint checked on first synthesis")

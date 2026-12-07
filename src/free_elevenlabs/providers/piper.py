"""Piper local provider (rhasspy/piper via piper-tts).

Fast local neural TTS (ONNX). Voices download on first use from the
rhasspy/piper-voices Hugging Face repository. Piper code is MIT; voice
models carry their own licenses (mostly CC0/CC-BY) — output is therefore
labeled PER_VOICE_LICENSE with the license named per voice. Requires the
`piper` extra: `uv tool install "free-elevenlabs[piper]"`.
"""

from __future__ import annotations

import asyncio
import json
import wave
from io import BytesIO
from pathlib import Path
from typing import Any

from free_elevenlabs.audio import chunk_text, concat_wav, ensure_format
from free_elevenlabs.httpclient import make_client
from free_elevenlabs.models import AudioFormat, CommercialRights, SynthesisRequest, Voice
from free_elevenlabs.providers.base import ProviderTransient, ProviderUnavailable

_HF_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"

# (voice, language, gender, display, license, hf path stem)
_CURATED: list[tuple[str, str, str, str, str, str]] = [
    ("en_US-lessac-medium", "en-US", "female", "Lessac", "CC0 (LibriVox-derived)", "en/en_US/lessac/medium/en_US-lessac-medium"),
    ("en_US-amy-medium", "en-US", "female", "Amy", "CC0", "en/en_US/amy/medium/en_US-amy-medium"),
    ("en_US-ryan-high", "en-US", "male", "Ryan", "CC0", "en/en_US/ryan/high/en_US-ryan-high"),
    ("en_GB-alan-medium", "en-GB", "male", "Alan", "CC0", "en/en_GB/alan/medium/en_GB-alan-medium"),
    ("en_GB-cori-medium", "en-GB", "female", "Cori", "CC0", "en/en_GB/cori/medium/en_GB-cori-medium"),
    ("de_DE-thorsten-medium", "de-DE", "male", "Thorsten", "CC0", "de/de_DE/thorsten/medium/de_DE-thorsten-medium"),
    ("fr_FR-siwis-medium", "fr-FR", "female", "Siwis", "CC0", "fr/fr_FR/siwis/medium/fr_FR-siwis-medium"),
    ("es_ES-davefx-medium", "es-ES", "male", "DaveFX", "CC0", "es/es_ES/davefx/medium/es_ES-davefx-medium"),
    ("pt_BR-faber-medium", "pt-BR", "male", "Faber", "CC0", "pt/pt_BR/faber/medium/pt_BR-faber-medium"),
    ("it_IT-riccardo-x_low", "it-IT", "male", "Riccardo", "CC0", "it/it_IT/riccardo/x_low/it_IT-riccardo-x_low"),
    ("nl_NL-mls-medium", "nl-NL", "female", "MLS", "CC0", "nl/nl_NL/mls/medium/nl_NL-mls-medium"),
    ("ru_RU-dmitri-medium", "ru-RU", "male", "Dmitri", "CC0", "ru/ru_RU/dmitri/medium/ru_RU-dmitri-medium"),
    ("uk_UA-ukrainian_tts-medium", "uk-UA", "female", "Ukrainian", "CC0", "uk/uk_UA/ukrainian_tts/medium/uk_UA-ukrainian_tts-medium"),
    ("vi_VN-vais1000-medium", "vi-VN", "female", "VAIS1000", "CC0", "vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium"),
]

_VOICE_PATHS: dict[str, str] = {row[0]: row[5] for row in _CURATED}


class PiperProvider:
    name = "piper"
    monthly_free_chars: int | None = None
    native_formats = frozenset({AudioFormat.WAV})

    def __init__(self, model_dir: Path) -> None:
        self._model_dir = model_dir
        self._engines: dict[str, Any] = {}
        self._load_lock = asyncio.Lock()

    def quota_bucket(self, voice: Voice) -> tuple[str, int | None]:
        return (self.name, self.monthly_free_chars)

    def _deps_present(self) -> bool:
        import importlib.util

        return importlib.util.find_spec("piper") is not None

    def is_configured(self) -> bool:
        return self._deps_present()

    def config_hint(self) -> str:
        return 'Install the local extra: uv tool install "free-elevenlabs[piper]" (voices download on first use).'

    def voices(self) -> list[Voice]:
        return [
            Voice(
                id=f"piper:{voice}",
                provider=self.name,
                provider_voice=voice,
                language=language,
                gender=gender,
                name=f"{display} (Piper)",
                commercial_rights=CommercialRights.PER_VOICE_LICENSE,
                quality_tier=4,
                description=f"Piper local voice; voice license: {license_name}. Unlimited, runs on your CPU.",
            )
            for voice, language, gender, display, license_name, _path in _CURATED
        ]

    async def _download(self, url: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        async with make_client(timeout=300.0, follow_redirects=True) as client:
            async with client.stream("GET", url) as response:
                response.raise_for_status()
                with tmp.open("wb") as handle:
                    async for block in response.aiter_bytes(chunk_size=1 << 20):
                        handle.write(block)
        tmp.replace(dest)

    async def _ensure_engine(self, voice_name: str) -> Any:
        cached = self._engines.get(voice_name)
        if cached is not None:
            return cached
        async with self._load_lock:
            cached = self._engines.get(voice_name)
            if cached is not None:
                return cached
            if not self._deps_present():
                raise ProviderUnavailable(self.name, self.config_hint())
            stem = _VOICE_PATHS.get(voice_name)
            if stem is None:
                raise ProviderTransient(self.name, f"unknown Piper voice: {voice_name}")
            model_path = self._model_dir / f"{voice_name}.onnx"
            config_path = self._model_dir / f"{voice_name}.onnx.json"
            try:
                if not model_path.exists():
                    await self._download(f"{_HF_BASE}/{stem}.onnx", model_path)
                if not config_path.exists():
                    await self._download(f"{_HF_BASE}/{stem}.onnx.json", config_path)
            except Exception as exc:
                raise ProviderTransient(self.name, f"Piper voice download failed: {exc}") from exc
            from piper import PiperVoice

            engine = await asyncio.to_thread(PiperVoice.load, str(model_path), str(config_path))
            self._engines[voice_name] = engine
            return engine

    def _render_chunk(self, engine: Any, text: str, request: SynthesisRequest) -> bytes:
        from piper import SynthesisConfig

        config = SynthesisConfig(length_scale=1.0 / max(0.5, min(2.0, request.speed)))
        buffer = BytesIO()
        with wave.open(buffer, "wb") as wav_writer:
            engine.synthesize_wav(text, wav_writer, syn_config=config)
        return buffer.getvalue()

    async def synthesize(self, request: SynthesisRequest) -> bytes:
        engine = await self._ensure_engine(request.voice.provider_voice)
        chunks = chunk_text(request.text, 800)
        try:
            parts = [
                await asyncio.to_thread(self._render_chunk, engine, chunk, request)
                for chunk in chunks
            ]
        except Exception as exc:
            raise ProviderTransient(self.name, f"Piper synthesis failed: {exc}") from exc
        return ensure_format(concat_wav(parts), AudioFormat.WAV, request.audio_format)

    async def health(self) -> tuple[bool, str]:
        if not self._deps_present():
            return (False, self.config_hint())
        return (True, "piper-tts installed; voices download on first use")


def voice_config_sample_rate(config_path: Path) -> int:
    """Read sample rate from a Piper voice config (helper for tests/docs)."""
    data: Any = json.loads(config_path.read_text(encoding="utf-8"))
    return int(data["audio"]["sample_rate"])

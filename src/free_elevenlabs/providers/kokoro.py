"""Kokoro local provider (Kokoro-82M via kokoro-onnx).

Runs entirely on the user's machine: unlimited, no key, no network after
the one-time model download (~340 MB). Kokoro weights are Apache-2.0, so
output is commercially usable. Requires the `kokoro` extra:
`uv tool install "free-elevenlabs[kokoro]"`.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from free_elevenlabs.audio import chunk_text, concat_wav, ensure_format
from free_elevenlabs.httpclient import make_client
from free_elevenlabs.models import AudioFormat, CommercialRights, SynthesisRequest, Voice
from free_elevenlabs.providers.base import ProviderTransient, ProviderUnavailable

_MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
_VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"

# (voice, language, gender, display)
_CURATED: list[tuple[str, str, str, str]] = [
    ("af_heart", "en-US", "female", "Heart"),
    ("af_bella", "en-US", "female", "Bella"),
    ("af_nicole", "en-US", "female", "Nicole"),
    ("af_sarah", "en-US", "female", "Sarah"),
    ("am_adam", "en-US", "male", "Adam"),
    ("am_michael", "en-US", "male", "Michael"),
    ("bf_emma", "en-GB", "female", "Emma"),
    ("bm_george", "en-GB", "male", "George"),
    ("jf_alpha", "ja-JP", "female", "Alpha"),
    ("zf_xiaobei", "zh-CN", "female", "Xiaobei"),
    ("ef_dora", "es-ES", "female", "Dora"),
    ("ff_siwis", "fr-FR", "female", "Siwis"),
    ("hf_alpha", "hi-IN", "female", "Alpha"),
    ("pf_dora", "pt-BR", "female", "Dora"),
]

# espeak-ng language codes are not BCP-47: Mandarin is "cmn" ("zh" is
# rejected) and French needs "fr-fr" (bare "fr" is rejected). Every value
# must stay in espeak-ng's supported set; see regression 001.
_LANG_MAP: dict[str, str] = {
    "en-US": "en-us",
    "en-GB": "en-gb",
    "ja-JP": "ja",
    "zh-CN": "cmn",
    "es-ES": "es",
    "fr-FR": "fr-fr",
    "hi-IN": "hi",
    "pt-BR": "pt-br",
}


class KokoroProvider:
    name = "kokoro"
    monthly_free_chars: int | None = None
    native_formats = frozenset({AudioFormat.WAV})

    def __init__(self, model_dir: Path) -> None:
        self._model_dir = model_dir
        self._engine: Any = None
        self._load_lock = asyncio.Lock()

    def quota_bucket(self, voice: Voice) -> tuple[str, int | None]:
        return (self.name, self.monthly_free_chars)

    def _deps_present(self) -> bool:
        import importlib.util

        return (
            importlib.util.find_spec("kokoro_onnx") is not None
            and importlib.util.find_spec("soundfile") is not None
        )

    def is_configured(self) -> bool:
        return self._deps_present()

    def config_hint(self) -> str:
        return 'Install the local extra: uv tool install "free-elevenlabs[kokoro]" (downloads ~340 MB model on first use).'

    def voices(self) -> list[Voice]:
        return [
            Voice(
                id=f"kokoro:{voice}",
                provider=self.name,
                provider_voice=voice,
                language=language,
                gender=gender,
                name=f"{display} (Kokoro)",
                commercial_rights=CommercialRights.ALLOWED,
                quality_tier=2,
                description="Kokoro-82M local voice (Apache-2.0); unlimited, runs on your CPU.",
            )
            for voice, language, gender, display in _CURATED
        ]

    async def _download(self, url: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        async with make_client(timeout=600.0, follow_redirects=True) as client:
            async with client.stream("GET", url) as response:
                response.raise_for_status()
                with tmp.open("wb") as handle:
                    async for block in response.aiter_bytes(chunk_size=1 << 20):
                        handle.write(block)
        tmp.replace(dest)

    async def _ensure_engine(self) -> Any:
        if self._engine is not None:
            return self._engine
        async with self._load_lock:
            if self._engine is not None:
                return self._engine
            if not self._deps_present():
                raise ProviderUnavailable(self.name, self.config_hint())
            model_path = self._model_dir / "kokoro-v1.0.onnx"
            voices_path = self._model_dir / "voices-v1.0.bin"
            try:
                if not model_path.exists():
                    await self._download(_MODEL_URL, model_path)
                if not voices_path.exists():
                    await self._download(_VOICES_URL, voices_path)
            except Exception as exc:
                raise ProviderTransient(self.name, f"Kokoro model download failed: {exc}") from exc
            from kokoro_onnx import Kokoro

            self._engine = await asyncio.to_thread(Kokoro, str(model_path), str(voices_path))
            return self._engine

    def _render_chunk(self, engine: Any, text: str, request: SynthesisRequest) -> bytes:
        import soundfile as sf
        from io import BytesIO

        lang = _LANG_MAP.get(request.voice.language, "en-us")
        samples, sample_rate = engine.create(
            text,
            voice=request.voice.provider_voice,
            speed=max(0.5, min(2.0, request.speed)),
            lang=lang,
        )
        buffer = BytesIO()
        sf.write(buffer, samples, sample_rate, format="WAV", subtype="PCM_16")
        return buffer.getvalue()

    async def synthesize(self, request: SynthesisRequest) -> bytes:
        engine = await self._ensure_engine()
        chunks = chunk_text(request.text, 600)
        try:
            parts = [
                await asyncio.to_thread(self._render_chunk, engine, chunk, request)
                for chunk in chunks
            ]
        except ProviderTransient:
            raise
        except Exception as exc:
            raise ProviderTransient(self.name, f"Kokoro synthesis failed: {exc}") from exc
        return ensure_format(concat_wav(parts), AudioFormat.WAV, request.audio_format)

    async def health(self) -> tuple[bool, str]:
        if not self._deps_present():
            return (False, self.config_hint())
        downloaded = (self._model_dir / "kokoro-v1.0.onnx").exists()
        return (True, "kokoro-onnx installed" + ("; model downloaded" if downloaded else "; model downloads on first use"))

"""Quickstart: synthesize speech three ways.

Run the server first:  free-elevenlabs serve
Then:                  python examples/quickstart.py
"""

from __future__ import annotations

import asyncio

from free_elevenlabs.app import build_router
from free_elevenlabs.config import Settings
from free_elevenlabs.models import AudioFormat


async def main() -> None:
    router = build_router(Settings.from_env())

    # 1. OpenAI alias voice (routes automatically, fails over as needed).
    voice = router.catalog.resolve("alloy")
    assert voice is not None
    result = await router.synthesize(
        "One API in front of every free voice supply.", voice
    )
    open("quickstart-alias.mp3", "wb").write(result.audio)
    print(f"alias  -> {result.provider} [{result.voice_id}] rights={result.commercial_rights.value}")

    # 2. A specific catalog voice.
    voice = router.catalog.resolve("edge:vi-VN-HoaiMyNeural")
    assert voice is not None
    result = await router.synthesize(
        "Tiếng Việt cũng miễn phí, qua cùng một API.", voice
    )
    open("quickstart-vietnamese.mp3", "wb").write(result.audio)
    print(f"vi-VN  -> {result.provider} [{result.voice_id}]")

    # 3. WAV output, pinned to a local provider (needs the `local` extra).
    voice = router.catalog.resolve("kokoro:af_heart")
    if voice is not None:
        try:
            result = await router.synthesize(
                "Local voices never run out of quota.",
                voice,
                audio_format=AudioFormat.WAV,
                pinned_provider="kokoro",
            )
            open("quickstart-local.wav", "wb").write(result.audio)
            print(f"local  -> {result.provider} [{result.voice_id}]")
        except Exception as exc:
            print(f"local skipped ({exc}) — install the local extra to try it")


if __name__ == "__main__":
    asyncio.run(main())

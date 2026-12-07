"""Narrate a faceless-video script into scene MP3s + timed subtitles.

What this shows:
- `narrate_script` splits script.txt into scenes and synthesizes one
  MP3 per scene through the quota-aware router (zero keys needed:
  the Edge-TTS tier works out of the box).
- A combined narration.srt is written with timestamps offset across
  scenes by each scene's real audio duration.
- The ffmpeg commands to concatenate the scenes and mux the audio
  (with burned-in or sidecar subtitles) onto a slide video.

Run:
    uv run python examples/video_narration/narrate.py
    # or: free-elevenlabs narrate examples/video_narration/script.txt --out-dir scenes
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from free_elevenlabs.app import build_router
from free_elevenlabs.config import Settings
from free_elevenlabs.narration import narrate_script
from free_elevenlabs.subtitles import format_srt

HERE = Path(__file__).resolve().parent


async def main() -> None:
    router = build_router(Settings.from_env())
    voice = router.catalog.resolve("alloy")
    assert voice is not None
    script = (HERE / "script.txt").read_text(encoding="utf-8")
    narration = await narrate_script(router, script, voice)

    out_dir = HERE / "scenes"
    out_dir.mkdir(exist_ok=True)
    print(f"{'scene':>5}  {'chars':>6}  {'provider':<10} {'duration':>8}  file")
    for scene in narration.scenes:
        filename = f"{scene.index:03d}.mp3"
        (out_dir / filename).write_bytes(scene.audio)
        print(
            f"{scene.index:>5}  {len(scene.text):>6}  {scene.provider:<10} "
            f"{scene.duration_seconds:>7.1f}s  {filename}"
        )
    (out_dir / "narration.srt").write_text(
        format_srt(list(narration.segments)), encoding="utf-8"
    )
    print(
        f"{len(narration.scenes)} scenes, {narration.total_duration_seconds:.1f}s total, "
        f"timings: {narration.timing_source.value} -> {out_dir}/"
    )
    print()
    print("Mux onto a slide video (replace slides.mp4 with your visuals):")
    print("  cd scenes && printf \"file '%s'\\n\" 0*.mp3 > list.txt")
    print("  ffmpeg -f concat -safe 0 -i list.txt -c copy narration.mp3")
    print(
        "  ffmpeg -i slides.mp4 -i narration.mp3 -i narration.srt "
        "-c:v copy -c:a aac -c:s mov_text -shortest video.mp4"
    )


if __name__ == "__main__":
    asyncio.run(main())

"""MCP server: free speech for agents.

Exposes four tools over stdio:
- speak(text, voice, format, subtitles?) -> base64 audio (+ SRT/VTT)
- narrate(script, voice)                 -> per-scene audio + combined SRT
- list_voices(language?)                 -> unified catalog
- quota_status()                         -> provider health + remaining free quota

Requires the `mcp` extra: `uv tool install "free-elevenlabs[mcp]"`.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from typing import Any, Protocol, cast

from free_elevenlabs.app import build_router
from free_elevenlabs.config import Settings
from free_elevenlabs.models import AudioFormat
from free_elevenlabs.narration import narrate_script
from free_elevenlabs.router import RouterError
from free_elevenlabs.subtitles import format_srt, format_vtt


class _McpServer(Protocol):
    """Minimal surface shared by mcp 2.x MCPServer and mcp 1.x FastMCP."""

    def tool(self) -> Callable[[Callable[..., Any]], Callable[..., Any]]: ...

    def run(self) -> None: ...


def _server_class() -> Callable[[str], _McpServer]:
    try:
        from mcp.server.mcpserver import MCPServer

        return cast("Callable[[str], _McpServer]", MCPServer)
    except ImportError:
        try:
            import importlib

            module = importlib.import_module("mcp.server.fastmcp")
            return cast("Callable[[str], _McpServer]", module.FastMCP)
        except (ImportError, AttributeError) as exc:
            raise SystemExit(
                'MCP support needs the mcp extra: uv tool install "free-elevenlabs[mcp]"'
            ) from exc


def run_mcp() -> None:
    settings = Settings.from_env()
    router = build_router(settings)
    server = _server_class()("free-elevenlabs")

    @server.tool()
    async def speak(
        text: str, voice: str = "alloy", format: str = "mp3", subtitles: bool = False
    ) -> dict[str, Any]:
        """Convert text to speech using free TTS supply. Returns base64 audio.

        With subtitles=true, also returns timed segments plus SRT/VTT
        text; timing_source says whether timings are provider-exact
        (Edge sentence boundaries) or estimated from real duration.
        """
        resolved = router.catalog.resolve(voice)
        if resolved is None:
            return {"error": f"unknown voice: {voice}"}
        try:
            audio_format = AudioFormat(format.lower())
        except ValueError:
            return {"error": f"unsupported format: {format}"}
        try:
            if subtitles:
                timed = await router.synthesize_timed(
                    text, resolved, audio_format=audio_format
                )
                result = timed.result
            else:
                result = await router.synthesize(text, resolved, audio_format=audio_format)
                timed = None
        except RouterError as exc:
            return {"error": "all providers failed", "failures": exc.failures}
        payload: dict[str, Any] = {
            "audio_base64": base64.b64encode(result.audio).decode("ascii"),
            "format": result.audio_format.value,
            "provider": result.provider,
            "voice": result.voice_id,
            "commercial_rights": result.commercial_rights.value,
            "chars_billed": result.chars_billed,
        }
        if timed is not None:
            payload["duration_seconds"] = round(timed.duration_seconds, 3)
            payload["timing_source"] = timed.timing_source.value
            payload["segments"] = [
                {"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text}
                for s in timed.segments
            ]
            payload["srt"] = format_srt(list(timed.segments))
            payload["vtt"] = format_vtt(list(timed.segments))
        return payload

    @server.tool()
    async def narrate(script: str, voice: str = "alloy") -> dict[str, Any]:
        """Narrate a video script scene by scene.

        Scenes split on blank lines or [scene] markers. Returns one
        base64 MP3 per scene plus a combined SRT whose timestamps are
        offset across scenes by real audio durations — ready to mux
        onto a video with ffmpeg.
        """
        resolved = router.catalog.resolve(voice)
        if resolved is None:
            return {"error": f"unknown voice: {voice}"}
        try:
            narration = await narrate_script(router, script, resolved)
        except ValueError as exc:
            return {"error": str(exc)}
        except RouterError as exc:
            return {"error": "all providers failed", "failures": exc.failures}
        return {
            "scenes": [
                {
                    "index": scene.index,
                    "file": f"{scene.index:03d}.mp3",
                    "chars": len(scene.text),
                    "provider": scene.provider,
                    "voice": scene.voice_id,
                    "commercial_rights": scene.commercial_rights,
                    "duration_seconds": round(scene.duration_seconds, 3),
                    "timing_source": scene.timing_source.value,
                    "audio_base64": base64.b64encode(scene.audio).decode("ascii"),
                }
                for scene in narration.scenes
            ],
            "srt": format_srt(list(narration.segments)),
            "vtt": format_vtt(list(narration.segments)),
            "total_duration_seconds": round(narration.total_duration_seconds, 3),
            "timing_source": narration.timing_source.value,
        }

    @server.tool()
    async def list_voices(language: str = "") -> dict[str, Any]:
        """List available voices with commercial-rights labels."""
        voices = router.catalog.all_voices()
        if language:
            voices = [v for v in voices if v.language == language]
        return {
            "voices": [
                {
                    "id": v.id,
                    "language": v.language,
                    "gender": v.gender,
                    "provider": v.provider,
                    "commercial_rights": v.commercial_rights.value,
                }
                for v in voices
            ]
        }

    @server.tool()
    async def quota_status() -> dict[str, Any]:
        """Show remaining free quota per provider for this month."""
        health = await router.health()
        return {
            "providers": [
                {
                    "provider": h.provider,
                    "available": h.available,
                    "quota_used": h.quota_used,
                    "quota_limit": h.quota_limit,
                    "quota_remaining": h.quota_remaining,
                }
                for h in health
            ]
        }

    server.run()

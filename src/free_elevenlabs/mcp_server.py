"""MCP server: free speech for agents.

Exposes three tools over stdio:
- speak(text, voice, format) -> base64 audio + provider/rights metadata
- list_voices(language?)     -> unified catalog
- quota_status()             -> provider health + remaining free quota

Requires the `mcp` extra: `uv tool install "free-elevenlabs[mcp]"`.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from typing import Any, Protocol, cast

from free_elevenlabs.app import build_router
from free_elevenlabs.config import Settings
from free_elevenlabs.models import AudioFormat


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
    async def speak(text: str, voice: str = "alloy", format: str = "mp3") -> dict[str, Any]:
        """Convert text to speech using free TTS supply. Returns base64 audio."""
        resolved = router.catalog.resolve(voice)
        if resolved is None:
            return {"error": f"unknown voice: {voice}"}
        try:
            audio_format = AudioFormat(format.lower())
        except ValueError:
            return {"error": f"unsupported format: {format}"}
        result = await router.synthesize(text, resolved, audio_format=audio_format)
        return {
            "audio_base64": base64.b64encode(result.audio).decode("ascii"),
            "format": result.audio_format.value,
            "provider": result.provider,
            "voice": result.voice_id,
            "commercial_rights": result.commercial_rights.value,
            "chars_billed": result.chars_billed,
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

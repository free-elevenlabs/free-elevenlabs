"""Command-line interface.

    free-elevenlabs serve                 # OpenAI-compatible server on 127.0.0.1:8790
    free-elevenlabs say "Hello" -o hi.mp3 # one-command synthesis
    free-elevenlabs voices                # unified voice catalog
    free-elevenlabs status                # provider health + quota
    free-elevenlabs mcp                   # MCP server for agents
"""

from __future__ import annotations

import asyncio
import sys
from dataclasses import replace
from pathlib import Path
from typing import Annotated

import typer

from free_elevenlabs import __version__
from free_elevenlabs.app import build_router
from free_elevenlabs.config import Settings
from free_elevenlabs.models import AudioFormat
from free_elevenlabs.narration import narrate_script
from free_elevenlabs.router import Router, RouterError
from free_elevenlabs.server import serve as serve_http
from free_elevenlabs.subtitles import format_srt, format_vtt

app = typer.Typer(help="Free text-to-speech router: one API over every free voice supply.")


def _router() -> tuple[Settings, Router]:
    settings = Settings.from_env()
    return settings, build_router(settings)


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="Bind host (default 127.0.0.1)")] = "",
    port: Annotated[int, typer.Option(help="Bind port")] = 0,
) -> None:
    """Run the OpenAI-compatible speech server."""
    settings = Settings.from_env()
    if host:
        settings = replace(settings, host=host)
    if port:
        settings = replace(settings, port=port)
    router = build_router(settings)
    typer.echo(f"free-elevenlabs v{__version__} on http://{settings.host}:{settings.port}")
    typer.echo("POST /v1/audio/speech · GET /v1/audio/voices · GET /health")
    serve_http(settings, router)


@app.command()
def say(
    text: Annotated[str, typer.Argument(help="Text to speak")],
    voice: Annotated[str, typer.Option("--voice", "-v", help="Voice id or OpenAI alias")] = "alloy",
    output: Annotated[Path | None, typer.Option("--output", "-o", help="Output file (default: stdout)")] = None,
    fmt: Annotated[str, typer.Option("--format", "-f", help="mp3|wav|opus|flac|pcm")] = "mp3",
    speed: Annotated[float, typer.Option(help="Speed 0.25–4.0")] = 1.0,
    subtitles: Annotated[
        Path | None,
        typer.Option("--subtitles", help="Also write subtitles (.srt or .vtt by extension)"),
    ] = None,
) -> None:
    """Synthesize speech to a file (or stdout). Works with zero keys via Edge-TTS."""
    _settings, router = _router()
    resolved = router.catalog.resolve(voice)
    if resolved is None:
        typer.echo(f"unknown voice: {voice} (try `free-elevenlabs voices`)", err=True)
        raise typer.Exit(code=2)
    try:
        audio_format = AudioFormat(fmt.lower())
    except ValueError:
        typer.echo(f"unsupported format: {fmt}", err=True)
        raise typer.Exit(code=2) from None
    if subtitles is not None and subtitles.suffix.lower() not in (".srt", ".vtt"):
        typer.echo(f"unsupported subtitle extension: {subtitles.suffix} (use .srt or .vtt)", err=True)
        raise typer.Exit(code=2)
    try:
        if subtitles is not None:
            timed = asyncio.run(
                router.synthesize_timed(text, resolved, audio_format=audio_format, speed=speed)
            )
            result = timed.result
        else:
            result = asyncio.run(
                router.synthesize(text, resolved, audio_format=audio_format, speed=speed)
            )
            timed = None
    except RouterError as exc:
        typer.echo("all providers failed:", err=True)
        for failure in exc.failures:
            typer.echo(f"  - {failure}", err=True)
        raise typer.Exit(code=1) from exc
    if output is None:
        sys.stdout.buffer.write(result.audio)
    else:
        output.write_bytes(result.audio)
        typer.echo(
            f"wrote {output} ({len(result.audio):,} bytes) via {result.provider} "
            f"[{result.voice_id}, rights: {result.commercial_rights.value}]",
            err=True,
        )
    if subtitles is not None and timed is not None:
        rendered = (
            format_vtt(list(timed.segments))
            if subtitles.suffix.lower() == ".vtt"
            else format_srt(list(timed.segments))
        )
        subtitles.write_text(rendered, encoding="utf-8")
        typer.echo(
            f"wrote {subtitles} ({len(timed.segments)} cues, timings: {timed.timing_source.value})",
            err=True,
        )


@app.command()
def narrate(
    script: Annotated[Path, typer.Argument(help="Narration script (.txt); scenes split on blank lines or [scene] markers")],
    out_dir: Annotated[Path, typer.Option("--out-dir", help="Directory for scene audio + narration.srt")] = Path("scenes"),
    voice: Annotated[str, typer.Option("--voice", "-v", help="Voice id or OpenAI alias")] = "alloy",
    fmt: Annotated[str, typer.Option("--format", "-f", help="mp3|wav")] = "mp3",
    speed: Annotated[float, typer.Option(help="Speed 0.25–4.0")] = 1.0,
    gap: Annotated[float, typer.Option(help="Silence gap between scenes in the subtitle timeline (seconds)")] = 0.0,
    subtitles_format: Annotated[str, typer.Option("--subtitles-format", help="srt|vtt|both")] = "srt",
) -> None:
    """Narrate a video script: one audio file per scene plus combined subtitles."""
    _settings, router = _router()
    resolved = router.catalog.resolve(voice)
    if resolved is None:
        typer.echo(f"unknown voice: {voice} (try `free-elevenlabs voices`)", err=True)
        raise typer.Exit(code=2)
    if fmt.lower() not in ("mp3", "wav"):
        typer.echo(f"unsupported format: {fmt} (narrate supports mp3|wav)", err=True)
        raise typer.Exit(code=2)
    if subtitles_format.lower() not in ("srt", "vtt", "both"):
        typer.echo(f"unsupported subtitles format: {subtitles_format}", err=True)
        raise typer.Exit(code=2)
    if not script.is_file():
        typer.echo(f"script not found: {script}", err=True)
        raise typer.Exit(code=2)
    try:
        narration = asyncio.run(
            narrate_script(
                router,
                script.read_text(encoding="utf-8"),
                resolved,
                audio_format=AudioFormat(fmt.lower()),
                speed=speed,
                gap_seconds=gap,
            )
        )
    except ValueError as exc:
        typer.echo(f"invalid script: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    except RouterError as exc:
        typer.echo("all providers failed:", err=True)
        for failure in exc.failures:
            typer.echo(f"  - {failure}", err=True)
        raise typer.Exit(code=1) from exc
    out_dir.mkdir(parents=True, exist_ok=True)
    extension = fmt.lower()
    typer.echo(f"{'scene':>5}  {'chars':>6}  {'provider':<10} {'duration':>8}  file")
    for scene in narration.scenes:
        filename = f"{scene.index:03d}.{extension}"
        (out_dir / filename).write_bytes(scene.audio)
        typer.echo(
            f"{scene.index:>5}  {len(scene.text):>6}  {scene.provider:<10} "
            f"{scene.duration_seconds:>7.1f}s  {filename}"
        )
    segments = list(narration.segments)
    if subtitles_format.lower() in ("srt", "both"):
        (out_dir / "narration.srt").write_text(format_srt(segments), encoding="utf-8")
    if subtitles_format.lower() in ("vtt", "both"):
        (out_dir / "narration.vtt").write_text(format_vtt(segments), encoding="utf-8")
    typer.echo(
        f"{len(narration.scenes)} scenes, {narration.total_duration_seconds:.1f}s total, "
        f"timings: {narration.timing_source.value} -> {out_dir}/"
    )


@app.command()
def voices(
    provider: Annotated[str, typer.Option(help="Filter by provider")] = "",
    language: Annotated[str, typer.Option(help="Filter by language (e.g. en-US)")] = "",
) -> None:
    """List the unified voice catalog with commercial-rights labels."""
    _settings, router = _router()
    for voice in router.catalog.all_voices():
        if provider and voice.provider != provider:
            continue
        if language and voice.language != language:
            continue
        typer.echo(
            f"{voice.id:36} {voice.language:8} {voice.gender:6} "
            f"tier {voice.quality_tier}  rights: {voice.commercial_rights.value}"
        )


@app.command()
def status() -> None:
    """Show provider health and remaining free quota."""
    _settings, router = _router()
    health = asyncio.run(router.health())
    for entry in health:
        if entry.quota_limit is None:
            quota = "unlimited"
        else:
            quota = f"{entry.quota_used:,}/{entry.quota_limit:,} chars (remaining {entry.quota_remaining:,})"
        state = "ready" if entry.available else "not configured" if not entry.configured else "unavailable"
        typer.echo(f"{entry.provider:10} {state:14} {quota}")
        typer.echo(f"{'':10} {entry.detail}")


@app.command()
def mcp() -> None:
    """Run the MCP server (stdio) for agent frameworks."""
    from free_elevenlabs.mcp_server import run_mcp

    run_mcp()


@app.command()
def version() -> None:
    """Print version."""
    typer.echo(__version__)


def main() -> None:
    app()


if __name__ == "__main__":
    main()

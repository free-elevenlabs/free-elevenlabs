"""OpenAI-compatible HTTP server.

Endpoints:
- POST /v1/audio/speech   OpenAI-compatible synthesis (drop-in for the
  OpenAI SDK: point base_url at this server and existing code works).
- GET  /v1/audio/voices   unified voice catalog with rights labels.
- GET  /v1/models         OpenAI-style model list.
- GET  /health            provider health + quota snapshot (JSON).
- GET  /                  status page (quota bars, provider health).

Security: binds 127.0.0.1 by default; non-loopback binds require an API
key (enforced at startup). Input is treated as plain text; SSML markup in
input is reduced to its text content, never executed.
"""

from __future__ import annotations

import html
import re
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from free_elevenlabs import __version__
from free_elevenlabs.catalog import (
    AUTO_MODELS,
    chars_to_hours,
    headline_premium_chars,
    headline_total_chars,
)
from free_elevenlabs.config import Settings
from free_elevenlabs.models import AudioFormat
from free_elevenlabs.providers.base import ProviderRejected
from free_elevenlabs.router import Router, RouterError
from free_elevenlabs.subtitles import format_srt, format_vtt

_SSML_MARKERS = re.compile(
    r"<\s*(speak|voice|prosody|audio|break|emphasis|say-as|phoneme|sub)\b", re.IGNORECASE
)
_ANY_TAG = re.compile(r"<[^>]+>")


def extract_plain_text(raw: str) -> str:
    """Reduce SSML-looking input to its text content (injection-safe)."""
    if _SSML_MARKERS.search(raw):
        return re.sub(r"\s+", " ", html.unescape(_ANY_TAG.sub(" ", raw))).strip()
    return raw


class SpeechRequest(BaseModel):
    model: str = "tts-1"
    input: str = Field(min_length=1)
    voice: str = "alloy"
    # Audio formats (mp3/wav/opus/flac/pcm) or subtitle formats
    # (srt/vtt: returns the subtitle file instead of audio).
    response_format: str = "mp3"
    speed: float = 1.0
    # When true, returns JSON with timed segments + base64 audio
    # instead of raw audio (takes precedence over srt/vtt).
    timestamps: bool = False


def create_app(settings: Settings, router: Router) -> FastAPI:
    app = FastAPI(title="free-elevenlabs", version=__version__)
    app.state.settings = settings
    app.state.router = router

    async def require_auth(authorization: str | None = Header(default=None)) -> None:
        if not settings.api_key:
            return
        if authorization != f"Bearer {settings.api_key}":
            raise HTTPException(status_code=401, detail="invalid or missing API key")

    @app.post("/v1/audio/speech", dependencies=[Depends(require_auth)])
    async def speech(body: SpeechRequest, request: Request) -> Response:
        if len(body.input) > settings.max_input_chars:
            raise HTTPException(
                status_code=413,
                detail=f"input exceeds {settings.max_input_chars} characters",
            )
        subtitle_format = body.response_format.lower()
        if subtitle_format in ("srt", "vtt"):
            audio_format = AudioFormat.MP3
        else:
            subtitle_format = ""
            try:
                audio_format = AudioFormat(body.response_format.lower())
            except ValueError:
                raise HTTPException(
                    status_code=400,
                    detail=f"unsupported response_format: {body.response_format}",
                ) from None
        voice = router.catalog.resolve(body.voice)
        if voice is None:
            raise HTTPException(status_code=400, detail=f"unknown voice: {body.voice}")
        pinned: str | None = None
        model = body.model.strip().lower()
        if model not in AUTO_MODELS:
            if router.provider(model) is None:
                raise HTTPException(status_code=400, detail=f"unknown model: {body.model}")
            pinned = model
            if voice.provider != pinned:
                fallback = router.catalog.best_for_language(voice.language, set())
                pinned_voice = None
                for candidate in router.catalog.all_voices():
                    if candidate.provider == pinned and candidate.language == voice.language:
                        pinned_voice = candidate
                        break
                voice = pinned_voice or fallback or voice
                if voice.provider != pinned:
                    raise HTTPException(
                        status_code=400,
                        detail=f"provider {pinned} has no voice for language {voice.language}",
                    )
        text = extract_plain_text(body.input)
        if not text:
            raise HTTPException(status_code=400, detail="input contains no speakable text")
        speed = max(0.25, min(4.0, body.speed))
        try:
            if subtitle_format or body.timestamps:
                timed = await router.synthesize_timed(
                    text, voice, audio_format=audio_format, speed=speed, pinned_provider=pinned
                )
                result = timed.result
            else:
                result = await router.synthesize(
                    text, voice, audio_format=audio_format, speed=speed, pinned_provider=pinned
                )
                timed = None
        except ProviderRejected as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RouterError as exc:
            raise HTTPException(
                status_code=502, detail={"message": "all providers failed", "failures": exc.failures}
            ) from exc
        headers = {
            "X-FreeElevenLabs-Provider": result.provider,
            "X-FreeElevenLabs-Voice": result.voice_id,
            "X-FreeElevenLabs-Commercial-Rights": result.commercial_rights.value,
            "X-FreeElevenLabs-Chars": str(result.chars_billed),
        }
        if result.fell_back_from:
            headers["X-FreeElevenLabs-Fell-Back-From"] = ",".join(result.fell_back_from)
        if timed is not None:
            headers["X-FreeElevenLabs-Timing-Source"] = timed.timing_source.value
            headers["X-FreeElevenLabs-Duration"] = f"{timed.duration_seconds:.3f}"
        if body.timestamps and timed is not None:
            import base64

            return JSONResponse(
                content={
                    "audio_base64": base64.b64encode(result.audio).decode("ascii"),
                    "format": result.audio_format.value,
                    "provider": result.provider,
                    "voice": result.voice_id,
                    "commercial_rights": result.commercial_rights.value,
                    "chars_billed": result.chars_billed,
                    "duration_seconds": round(timed.duration_seconds, 3),
                    "timing_source": timed.timing_source.value,
                    "segments": [
                        {
                            "start": round(seg.start, 3),
                            "end": round(seg.end, 3),
                            "text": seg.text,
                        }
                        for seg in timed.segments
                    ],
                },
                headers=headers,
            )
        if subtitle_format and timed is not None:
            if subtitle_format == "vtt":
                return Response(
                    content=format_vtt(list(timed.segments)),
                    media_type="text/vtt",
                    headers=headers,
                )
            return Response(
                content=format_srt(list(timed.segments)),
                media_type="application/x-subrip",
                headers=headers,
            )
        return Response(content=result.audio, media_type=audio_format.media_type, headers=headers)

    @app.get("/v1/audio/voices", dependencies=[Depends(require_auth)])
    async def voices() -> dict[str, Any]:
        return {
            "object": "list",
            "data": [
                {
                    "id": v.id,
                    "provider": v.provider,
                    "provider_voice": v.provider_voice,
                    "language": v.language,
                    "gender": v.gender,
                    "name": v.name,
                    "commercial_rights": v.commercial_rights.value,
                    "quality_tier": v.quality_tier,
                    "description": v.description,
                }
                for v in router.catalog.all_voices()
            ],
        }

    @app.get("/v1/models", dependencies=[Depends(require_auth)])
    async def models() -> dict[str, Any]:
        data = [
            {"id": m, "object": "model", "owned_by": "free-elevenlabs"}
            for m in sorted(AUTO_MODELS)
        ]
        data += [
            {"id": p.name, "object": "model", "owned_by": "free-elevenlabs"}
            for p in router.providers_in_order()
        ]
        return {"object": "list", "data": data}

    @app.get("/health")
    async def health() -> dict[str, Any]:
        providers = await router.health()
        return {
            "status": "ok",
            "version": __version__,
            "providers": [
                {
                    "provider": p.provider,
                    "available": p.available,
                    "configured": p.configured,
                    "detail": p.detail,
                    "quota_used": p.quota_used,
                    "quota_limit": p.quota_limit,
                    "quota_remaining": p.quota_remaining,
                }
                for p in providers
            ],
            "headline": {
                "premium_neural_chars_per_month": headline_premium_chars(),
                "total_chars_per_month": headline_total_chars(),
                "approx_hours_of_speech": round(chars_to_hours(headline_total_chars()), 1),
            },
        }

    @app.get("/", response_class=HTMLResponse)
    async def status_page() -> HTMLResponse:
        providers = await router.health()
        rows = ""
        for p in providers:
            if p.quota_limit is None:
                bar = '<div class="bar unlimited"></div>'
                quota_text = "unlimited (local)"
            else:
                pct = 100.0 * p.quota_used / p.quota_limit if p.quota_limit else 0.0
                bar = f'<div class="bar"><div class="fill" style="width:{pct:.1f}%"></div></div>'
                quota_text = f"{p.quota_used:,} / {p.quota_limit:,} chars this month"
            state = "ready" if p.available else ("not configured" if not p.configured else "unavailable")
            rows += (
                f"<tr><td><strong>{html.escape(p.provider)}</strong></td>"
                f"<td>{state}</td><td>{bar}<small>{quota_text}</small></td>"
                f"<td><small>{html.escape(p.detail)}</small></td></tr>"
            )
        premium = headline_premium_chars()
        total = headline_total_chars()
        hours = chars_to_hours(total)
        page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>free-elevenlabs status</title>
<style>
body{{font-family:system-ui,sans-serif;margin:2rem auto;max-width:860px;padding:0 1rem;color:#111}}
h1{{font-size:1.6rem}} table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #ddd;padding:.5rem;text-align:left;vertical-align:top}}
.bar{{background:#eee;border-radius:4px;height:10px;width:220px}}
.bar .fill{{background:#2563eb;height:10px;border-radius:4px}}
.bar.unlimited{{background:#16a34a}}
.hero{{background:#0f172a;color:#fff;border-radius:12px;padding:1.2rem 1.4rem}}
.hero b{{font-size:1.3rem}} code{{background:#f1f5f9;padding:.1rem .3rem;border-radius:4px}}
</style></head><body>
<div class="hero"><b>{total:,} free characters/month</b> ({premium:,} premium neural,
≈{hours:.0f} hours of speech) + unlimited local voices — routed through one
OpenAI-compatible API. Your keys, your quotas, hard-stopped before any charge.</div>
<h1>free-elevenlabs <small>v{__version__}</small></h1>
<p>POST <code>/v1/audio/speech</code> · GET <code>/v1/audio/voices</code> ·
GET <code>/health</code></p>
<table><tr><th>Provider</th><th>State</th><th>Free quota</th><th>Detail</th></tr>{rows}</table>
<p><small>Independent open-source project. Not affiliated with or endorsed by ElevenLabs.</small></p>
</body></html>"""
        return HTMLResponse(page)

    @app.exception_handler(404)
    async def not_found(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "not found"})

    return app


def serve(settings: Settings, router: Router) -> None:
    import uvicorn

    error = settings.validate_bind()
    if error:
        raise SystemExit(error)
    app = create_app(settings, router)
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")

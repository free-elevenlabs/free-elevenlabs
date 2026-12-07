# Changelog

## 0.2.1 — 2026-12-08

Bug-fix release.

- Fix the Mandarin Kokoro voice (`kokoro:zf_xiaobei`), which could never synthesize
  when pinned: the provider mapped zh-CN to the espeak code `zh`, which espeak-ng
  rejects; Mandarin is `cmn`. Router failover masked the failure, so the catalog
  advertised a voice that always errored when selected directly. Every catalog
  language is now pinned to an espeak-supported code by regression test 001.

## 0.2.0 — 2026-12-08

Video narration release: timed captions and batch scene narration for
faceless-video and AI-video workflows.

- Batch narration: `free-elevenlabs narrate script.txt --out-dir scenes/` splits a script into
  scenes (blank lines or `[scene]` markers), writes one numbered MP3 per scene, and emits a
  combined `narration.srt` offset across scenes by real audio durations, with a summary table.
- Subtitles everywhere: `say --subtitles out.srt|.vtt`; HTTP `response_format: "srt"|"vtt"`
  returns the subtitle file; `"timestamps": true` returns JSON segments + base64 audio.
- Timing honesty: Edge-TTS sentence boundaries are provider-exact; other providers get
  proportionally allocated cues over the real probed duration, labeled `estimated` in CLI
  output, the `X-FreeElevenLabs-Timing-Source` header, and MCP metadata.
- MCP: new `narrate` tool (script → scene MP3s + SRT/VTT); `speak` gains a `subtitles` option.
- Example: `examples/video_narration/` — script to scenes + SRT with the ffmpeg mux commands.
- Audio duration probing (MP3 frame-wise, WAV exact) underpins scene offsets; existing audio
  behavior and quota hard-stops unchanged.

## 0.1.0 — 2026-12-08

Initial release.

- OpenAI-compatible `POST /v1/audio/speech` over five free supplies: Google Cloud TTS (BYOK),
  Azure AI Speech (BYOK), Edge-TTS (no key), Kokoro (local), Piper (local).
- Quota ledger with hard stop: cloud providers are never called past their published free limits
  (Google Neural2 1M + Standard/WaveNet 4M, Azure F0 500k chars/mo).
- Quality-ordered failover with per-response provider/voice/commercial-rights headers.
- Unified catalog of 86 voices across 20+ languages; OpenAI voice aliases (`alloy`, `nova`, ...).
- CLI (`serve`, `say`, `voices`, `status`), MCP server (`speak`, `list_voices`, `quota_status`),
  status page with live quota bars.
- Security defaults: loopback-only bind unless an API key is set; SSML input reduced to text;
  keys never logged.
- Formats: mp3, wav, opus, flac, pcm. Long text chunked at sentence boundaries.

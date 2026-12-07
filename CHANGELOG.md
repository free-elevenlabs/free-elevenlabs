# Changelog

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

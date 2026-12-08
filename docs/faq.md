# FAQ

## Is this affiliated with ElevenLabs?

No. Free ElevenLabs is an independent open-source project. It routes text-to-speech requests to
free tiers (Google, Azure) and local open models (Kokoro, Piper, Edge-TTS). It does not use
ElevenLabs' API, voices, or infrastructure, and it is not endorsed by ElevenLabs.

## How is 5,500,000 characters/month calculated?

Sum of published recurring free allowances, verified 2026-12-08: Google Neural2 1,000,000 +
Azure Neural (F0) 500,000 + Google Standard/WaveNet 4,000,000 = 5,500,000. Google's Chirp 3 HD
and Studio families each carry an additional 1,000,000 allowance that the headline does not count.
One-time credits are excluded. At a typical narration pace of 750 characters/minute, 5.5M
characters is about 122 hours of speech. The local tier (Kokoro/Piper/Edge-TTS) is unlimited on
top of that. Sources are linked in the README's math table.

## Will Google or Azure bill me?

Not through this router. Google bills automatically past its free allowance; Azure's F0 tier
rejects requests past its allowance rather than billing (paid S0 bills per character). Either
way, Free ElevenLabs
keeps a monthly quota ledger and never sends a request that would cross the free limit — it fails
over to another provider instead. The ledger is a local JSON file
(`~/.local/share/free-elevenlabs/quota.json`); `free-elevenlabs status` shows exactly what remains.
(If you use the same keys in other tools, those tools are outside the ledger's protection.)

## Do I need API keys?

No. The Edge-TTS tier and local models work with zero keys. Keys unlock the premium Google/Azure
neural tiers. Setup takes ~5 minutes per provider: see [providers.md](providers.md).

## Can I use the audio commercially?

On the Google, Kokoro, and Piper (CC0 voices) tiers: yes. Azure is labeled `paid_tier_only`:
Microsoft grants commercial use of prebuilt neural output to paid-tier (S0) customers only, so
F0 free-tier audio carries no express commercial-use permission — generate final commercial
audio on S0 or pin a commercial-cleared tier. Edge-TTS output is labeled `unofficial_unclear`.
Every response carries its rights label; see [commercial-rights.md](commercial-rights.md).

## Does it work with the OpenAI SDK?

Yes. Point the SDK's `base_url` at `http://127.0.0.1:8790/v1`. `model="tts-1"` routes
automatically; OpenAI voice names (`alloy`, `nova`, ...) map to catalog voices. Formats: mp3, wav,
opus, flac, pcm (opus/flac conversion uses ffmpeg when a provider can't emit them natively).

## Can it clone voices?

No, deliberately. Voice cloning of real people is a legal and ethical minefield; v0.1 ships stock
voices only.

## What happens when a free tier runs out mid-month?

The router fails over in quality order (Google → Azure → Edge → Kokoro → Piper) and the response
headers name the provider that actually spoke (`X-FreeElevenLabs-Fell-Back-From` lists what was
skipped). Local voices never run out.

## Is my text sent anywhere?

Cloud tiers send text to Google/Microsoft under your own accounts, exactly as calling their APIs
directly would. Local tiers (Kokoro/Piper) never leave your machine. The server binds 127.0.0.1 by
default and refuses non-loopback binds without an API key.

## What languages are supported?

The catalog ships 80+ voices across 20+ languages, including English, German, French, Spanish,
Portuguese, Japanese, Korean, Chinese, Hindi, Vietnamese, Indonesian, Russian, Arabic, Italian,
Dutch, and Ukrainian. `free-elevenlabs voices --language vi-VN` filters by language.

## How do I run it for my agent framework?

`free-elevenlabs mcp` starts an MCP server (stdio) with `speak`, `list_voices`, and `quota_status`
tools. Or use the HTTP API — it is OpenAI-compatible, so most agent frameworks work unchanged.

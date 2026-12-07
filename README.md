<div align="center">

![Free ElevenLabs — 5,500,000 free characters of speech per month](docs/banner.png)

# 🎙️ Free ElevenLabs

### 5,500,000 free characters of speech per month — through one API.

**1,500,000 premium neural characters** (Google Neural2 + Azure) **+ 4,000,000 Standard/WaveNet**,
plus **unlimited local voices** (Kokoro, Piper, Edge-TTS) that need no keys at all.
≈122 hours of narration, every month, for $0 — with a hard stop that never lets a provider bill you.

[![CI](https://github.com/free-elevenlabs/free-elevenlabs/actions/workflows/ci.yml/badge.svg)](https://github.com/free-elevenlabs/free-elevenlabs/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org)
[![OpenAI-compatible](https://img.shields.io/badge/API-OpenAI--compatible-10a37f.svg)](#openai-compatible-drop-in)
[![MCP](https://img.shields.io/badge/MCP-server-8b5cf6.svg)](#mcp-server-for-agents)

*Independent open-source project. Not affiliated with or endorsed by ElevenLabs.*

</div>

ElevenLabs' free tier gives you 10,000 credits a month (~10 minutes of audio) and forbids commercial use.
Meanwhile Google and Azure publish **millions** of free neural characters every month, and open models
like Kokoro rival commercial voices on your own CPU. The catch: five providers, five APIs, five quota
systems, five different rules about what you may do with the audio.

**Free ElevenLabs is the router.** One OpenAI-compatible `/v1/audio/speech` endpoint in front of all of
it: quota-aware rotation across *your own* free-tier accounts, quality-ordered failover, a unified voice
catalog, and a commercial-rights label on every response — so you always know what you're allowed to
ship.

## ⚡ 60-second start (zero keys)

```bash
uv tool install git+https://github.com/free-elevenlabs/free-elevenlabs
free-elevenlabs say "Hello from free ElevenLabs. This cost zero dollars." -o hello.mp3
```

That already works: the Edge-TTS tier needs no account and no key. Start the server and every
OpenAI-SDK app you own can speak:

```bash
free-elevenlabs serve        # http://127.0.0.1:8790
```

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8790/v1", api_key="not-needed-locally")
audio = client.audio.speech.create(
    model="tts-1", voice="alloy",
    input="Your existing OpenAI code now speaks for free.",
)
audio.write_to_file("speech.mp3")
```

Unlock the premium neural tiers with one env var each (your own free accounts — see
[provider setup](docs/providers.md)):

```bash
export GOOGLE_TTS_API_KEY=...        # +1,000,000 Neural2 chars/mo
export AZURE_SPEECH_KEY=...          # +500,000 neural chars/mo
export AZURE_SPEECH_REGION=eastus
```

## 🔊 Hear it

Same sentence, four free supplies — click to play:

| Voice | Provider | Rights | Sample |
|---|---|---|---|
| Aria | Edge-TTS (no key) | unofficial endpoint | [▶ aria-edge.mp3](examples/samples/aria-edge.mp3) |
| Heart | Kokoro (local) | Apache-2.0, commercial OK | [▶ heart-kokoro.mp3](examples/samples/heart-kokoro.mp3) |
| Lessac | Piper (local) | CC0 voice | [▶ lessac-piper.mp3](examples/samples/lessac-piper.mp3) |
| HoaiMy (Vietnamese) | Edge-TTS (no key) | unofficial endpoint | [▶ hoaimy-edge.mp3](examples/samples/hoaimy-edge.mp3) |

## 🧮 The math (check it yourself)

Every number below is a *published, recurring* monthly free allowance, verified 2026-12-08.
One-time credits are excluded. The headline counts Google's Neural2 family only; Chirp 3 HD and
Studio each carry their own additional 1M allowance (listed, not counted).

| Provider | Tier | Free chars/mo | Premium neural | Source |
|---|---|---:|---|---|
| Google Cloud TTS | Neural2 | 1,000,000 | ✅ | [pricing](https://cloud.google.com/text-to-speech/pricing) |
| Azure AI Speech | Neural (F0) | 500,000 | ✅ | [pricing](https://azure.microsoft.com/en-us/pricing/details/speech/) |
| Google Cloud TTS | Standard / WaveNet | 4,000,000 | — | [pricing](https://cloud.google.com/text-to-speech/pricing) |
| **Headline total** | | **5,500,000** | **1,500,000 premium** | ≈122 h of speech at 750 chars/min |
| Google Cloud TTS | Chirp 3 HD | +1,000,000 | ✅ | not counted above |
| Google Cloud TTS | Studio | +1,000,000 | ✅ | not counted above |
| Edge-TTS | Microsoft Edge voices | no documented cap | ✅ | unofficial endpoint |
| Kokoro / Piper | local models | unlimited | ✅ | your CPU |

For scale: ElevenLabs' paid Creator plan is 100,000 characters/month. The free supply above is
**55× that** — before counting the unlimited local tier.

**The hard stop.** Google and Azure charge automatically past their free allowances. Free ElevenLabs
keeps a monthly quota ledger per provider and *never sends a request that would cross the free
limit* — it fails over to the next provider instead. Your bill stays $0 by construction, not by hope.

## 🆚 vs. ElevenLabs

| | ElevenLabs Free | ElevenLabs Creator ($22/mo) | **Free ElevenLabs** |
|---|---|---|---|
| Characters/month | 10,000 credits (~10 min) | 100,000 | **5,500,000 + unlimited local** |
| Commercial use | ❌ forbidden | ✅ | ✅ on Google/Azure/local tiers (labeled per response) |
| Attribution required | ✅ "elevenlabs.io" in title | — | ❌ |
| API access | limited | ✅ | ✅ OpenAI-compatible |
| Voice cloning | ❌ | ✅ | ❌ (deliberately — see below) |
| Runs offline | ❌ | ❌ | ✅ Kokoro/Piper tier |
| Your keys, your quotas | n/a | n/a | ✅ BYOK, hard-stopped |

## 🎚️ How routing works

1. Your request names a voice (OpenAI aliases like `alloy` work, or pick from 80+ catalog voices).
2. The router checks that provider's remaining free quota. Enough → synthesize there.
3. Quota spent or provider down → fail over to the best voice in the same language on the next
   provider, in quality order: Google → Azure → Edge → Kokoro → Piper.
4. Every response carries `X-FreeElevenLabs-Provider`, `X-FreeElevenLabs-Voice`, and
   `X-FreeElevenLabs-Commercial-Rights` headers — the audio never arrives without its license status.

```bash
free-elevenlabs voices --language vi-VN     # catalog with rights labels
free-elevenlabs status                      # quota remaining per provider
```

## 🔌 OpenAI-compatible drop-in

`POST /v1/audio/speech` accepts the OpenAI request shape (`model`, `input`, `voice`,
`response_format`: mp3/wav/opus/flac/pcm, `speed`). Models: `tts-1` / `tts-1-hd` for automatic
routing, or pin a provider (`google`, `azure`, `edge`, `kokoro`, `piper`). `GET /v1/audio/voices`
returns the unified catalog; `GET /health` returns provider health + quota; `GET /` is a status page
with live quota bars.

## 🤖 MCP server for agents

```bash
uv tool install "free-elevenlabs[mcp] @ git+https://github.com/free-elevenlabs/free-elevenlabs"
free-elevenlabs mcp    # stdio MCP server: speak, list_voices, quota_status
```

[![free-elevenlabs/free-elevenlabs MCP server](https://glama.ai/mcp/servers/free-elevenlabs/free-elevenlabs/badges/score.svg)](https://glama.ai/mcp/servers/free-elevenlabs/free-elevenlabs)

Browse this server's tools and quality score on its [Glama listing](https://glama.ai/mcp/servers/free-elevenlabs/free-elevenlabs), or test it online with the [MCP Inspector](https://glama.ai/mcp/inspector) before installing.

## 🖥️ Local voices (unlimited, offline)

```bash
uv tool install "free-elevenlabs[local] @ git+https://github.com/free-elevenlabs/free-elevenlabs"
free-elevenlabs say "Kokoro runs entirely on this machine." -v kokoro:af_heart -o local.mp3
```

Kokoro-82M (Apache-2.0) and Piper voices download once, then synthesize offline forever.

## 🛡️ Honest limits

- **Bring your own keys.** Cloud tiers run on *your* Google/Azure free-tier accounts. There is no
  shared key pool, no account farming, no circumvention — rotation happens across distinct providers
  under your own accounts, exactly as their terms allow.
- **Edge-TTS is unofficial.** It reaches Microsoft Edge's read-aloud voices without a key. It is not
  a supported Microsoft API; commercial rights are unclear, responses say so, and the router treats
  it as one adapter among many — if it disappears, nothing else breaks.
- **Rights differ per provider** and are labeled, never hidden: Google (commercial OK), Azure
  (commercial OK with synthetic-voice disclosure), Kokoro (Apache-2.0), Piper (per-voice license,
  mostly CC0), Edge (unofficial/unclear). Full table: [docs/commercial-rights.md](docs/commercial-rights.md).
- **No voice cloning.** Cloning real people's voices is a legal minefield; v0.1 ships without it.
- **Security defaults:** binds `127.0.0.1` only; any non-loopback bind requires
  `FREE_ELEVENLABS_API_KEY` or the server refuses to start. Keys are never logged. Input is treated
  as plain text — SSML markup is reduced to text, never executed.
- **Free tiers change.** Providers adjust quotas; the ledger follows published limits and the status
  page shows exactly what remains. If a provider bans aggregation, that adapter is removed in the
  next release.

## 📚 Docs

- [Provider setup guides](docs/providers.md) — get each free key in ~5 minutes
- [Commercial rights table](docs/commercial-rights.md) — what you may ship, per provider
- [FAQ](docs/faq.md)

## 🗺️ Roadmap

- [ ] Streaming synthesis (chunked audio as it renders)
- [ ] Transcription companion (Whisper/Groq free tiers — voice, both directions)
- [ ] More providers (IBM Watson Lite, Cartesia free tier, Gemini TTS)
- [ ] SSML passthrough (opt-in, sanitized)
- [ ] Voice-blend recipes for local models

## ⭐ Star history

[![Star History Chart](https://api.star-history.com/svg?repos=free-elevenlabs/free-elevenlabs&type=Date)](https://star-history.com/#free-elevenlabs/free-elevenlabs&Date)

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

*Independent open-source project. Not affiliated with or endorsed by ElevenLabs. ElevenLabs is a
trademark of ElevenLabs, Inc. This project routes requests to free tiers and local models operated
by third parties; all provider trademarks belong to their respective owners.*

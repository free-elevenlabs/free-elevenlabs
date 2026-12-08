# Commercial rights, per provider

Every synthesis response carries an `X-FreeElevenLabs-Commercial-Rights` header. This page explains
each label. It is a summary of provider terms as of 2026-12-08, not legal advice — check the
provider's current terms before shipping commercial products.

| Provider | Label | What it means |
|---|---|---|
| Google Cloud TTS | `allowed` | Audio may be used commercially. Google Cloud terms retain customer IP in Customer Data, which includes data derived through use of the services; the terms draw no free-vs-paid distinction for output rights. |
| Azure AI Speech | `paid_tier_only` | Microsoft's Product Terms grant commercial use of prebuilt neural voice output to **paid-tier (S0) customers only** ("For Customers of the paid tier TTS Service only, Customer may use the audio output of prebuilt neural voices generated using the TTS Service, including for commercial purposes"). F0 free-tier output — the tier this router uses — carries no express commercial-use permission. Treat F0 audio as prototyping/personal, or generate final commercial audio on S0. Microsoft's AI code of conduct also requires synthetic-voice disclosure where listeners could be misled, and prohibits impersonation/deception. |
| Kokoro (local) | `allowed` | Model weights are Apache-2.0. Output is yours. |
| Piper (local) | `per_voice_license` | Piper code is MIT; each voice model has its own license (the catalog voices are CC0). The voice description in `GET /v1/audio/voices` names the license. |
| Edge-TTS | `unofficial_unclear` | Unofficial Microsoft endpoint, not a supported API. Microsoft grants no explicit commercial license for this route. Use for prototyping/personal projects, or prefer Google/local tiers for commercial shipping. The router makes this a one-line choice: pin `model` to `google`, `kokoro`, or `piper`. |

## How the router enforces honesty

- **Your accounts only.** Cloud tiers run on your own Google/Azure free-tier accounts. There is no
  shared key pool and no multi-accounting; rotation happens across distinct providers.
- **Hard stop before billing.** The quota ledger never sends a request that would cross a published
  free limit. Google bills automatically past its allowance; Azure's F0 tier rejects requests past
  its allowance instead of billing (paid S0 bills per character). Through this router, neither
  surprise can happen.
- **Labels travel with the audio.** Provider, voice, and rights status are in response headers
  (HTTP) and tool results (MCP), so downstream pipelines can enforce their own policies.
- **No cloning.** v0.1 has no voice-cloning surface. Stock voices only.

## If a provider changes terms

Free tiers change. If a provider's terms stop allowing this routing shape, that adapter becomes
pass-through-only or is removed in the next release, and the change is noted in the changelog.

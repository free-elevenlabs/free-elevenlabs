# Commercial rights, per provider

Every synthesis response carries an `X-FreeElevenLabs-Commercial-Rights` header. This page explains
each label. It is a summary of provider terms as of 2026-12-08, not legal advice — check the
provider's current terms before shipping commercial products.

| Provider | Label | What it means |
|---|---|---|
| Google Cloud TTS | `allowed` | Audio may be used commercially under Google Cloud terms. Free-tier output carries the same rights as paid output. |
| Azure AI Speech | `allowed_with_disclosure` | Commercial use allowed. Microsoft's terms require disclosing that voices are synthetic in contexts where listeners could be misled, and prohibit impersonation/deception use cases. |
| Kokoro (local) | `allowed` | Model weights are Apache-2.0. Output is yours. |
| Piper (local) | `per_voice_license` | Piper code is MIT; each voice model has its own license (the catalog voices are CC0). The voice description in `GET /v1/audio/voices` names the license. |
| Edge-TTS | `unofficial_unclear` | Unofficial Microsoft endpoint, not a supported API. Microsoft grants no explicit commercial license for this route. Use for prototyping/personal projects, or prefer Google/Azure/local tiers for commercial shipping. The router makes this a one-line choice: pin `model` to `google`, `azure`, `kokoro`, or `piper`. |

## How the router enforces honesty

- **Your accounts only.** Cloud tiers run on your own Google/Azure free-tier accounts. There is no
  shared key pool and no multi-accounting; rotation happens across distinct providers.
- **Hard stop before billing.** The quota ledger never sends a request that would cross a published
  free limit. Google and Azure charge automatically past their allowances; through this router,
  that cannot happen.
- **Labels travel with the audio.** Provider, voice, and rights status are in response headers
  (HTTP) and tool results (MCP), so downstream pipelines can enforce their own policies.
- **No cloning.** v0.1 has no voice-cloning surface. Stock voices only.

## If a provider changes terms

Free tiers change. If a provider's terms stop allowing this routing shape, that adapter becomes
pass-through-only or is removed in the next release, and the change is noted in the changelog.

# Provider setup guides

Free ElevenLabs works with zero keys (Edge-TTS tier). Each key you add unlocks a premium neural
tier on *your own* free-tier account. Every guide below takes about five minutes.

## Edge-TTS — no setup

Nothing to configure. The router reaches Microsoft Edge's neural read-aloud voices with no account.
Note: this is an unofficial endpoint, not a supported Microsoft API. Commercial rights are unclear
and responses are labeled `unofficial_unclear`. If the endpoint disappears, the router fails over
to local voices automatically.

## Google Cloud Text-to-Speech — +1,000,000 Neural2 chars/mo (+4,000,000 Standard/WaveNet)

1. Open [Google Cloud Console](https://console.cloud.google.com) and create (or pick) a project.
2. Enable billing on the project. The free allowances apply automatically, but Google charges
   past them — Free ElevenLabs' quota ledger hard-stops at the free limit so you are never billed
   through this router. For extra safety, set a budget alert at $1 in Billing → Budgets.
3. Enable the **Cloud Text-to-Speech API** (APIs & Services → Library).
4. Create an API key (APIs & Services → Credentials → Create credentials → API key). Restrict the
   key to the Text-to-Speech API.
5. Export it:

   ```bash
   export GOOGLE_TTS_API_KEY=your-key-here
   ```

Free allowances (recurring monthly, [published pricing](https://cloud.google.com/text-to-speech/pricing)):
Neural2 1,000,000 chars, Chirp 3 HD 1,000,000, Studio 1,000,000, Standard/WaveNet 4,000,000.
The router tracks Neural2, Chirp 3 HD, and Standard/WaveNet as separate quota buckets.

## Azure AI Speech — +500,000 neural chars/mo

1. Open the [Azure Portal](https://portal.azure.com) and create a **Speech** resource
   (Azure AI services → Speech). Choose the **Free F0** pricing tier.
2. Open the resource → **Keys and Endpoint**. Copy a key and the region (e.g. `eastus`).
3. Export them:

   ```bash
   export AZURE_SPEECH_KEY=your-key-here
   export AZURE_SPEECH_REGION=eastus
   ```

The F0 tier includes 500,000 neural characters/month
([published pricing](https://azure.microsoft.com/en-us/pricing/details/speech/)). The F0 tier
allows 20 requests per 60 seconds; the router fails over on 429 responses.

## Kokoro (local) — unlimited

```bash
uv tool install "free-elevenlabs[kokoro] @ git+https://github.com/free-elevenlabs/free-elevenlabs"
free-elevenlabs say "Local and unlimited." -v kokoro:af_heart -o local.mp3
```

The Kokoro-82M model (~340 MB) downloads once into `~/.cache/free-elevenlabs/models`, then runs
fully offline on CPU. Weights are Apache-2.0; output is commercially usable.

## Piper (local) — unlimited

```bash
uv tool install "free-elevenlabs[piper] @ git+https://github.com/free-elevenlabs/free-elevenlabs"
free-elevenlabs say "Fast local speech." -v piper:en_US-lessac-medium -o local.mp3
```

Voices download on first use from the rhasspy/piper-voices repository. Piper is the fastest local
tier and covers languages Kokoro does not (including Vietnamese, German, Ukrainian).

## Verifying your setup

```bash
free-elevenlabs status
```

shows each provider's state and remaining free quota for the current month.

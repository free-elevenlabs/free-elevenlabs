# Contributing to Free ElevenLabs

Thanks for helping make free speech infrastructure better. This project moves fast — weekly
releases — and small, well-tested contributions land quickly.

## Development setup

```bash
git clone https://github.com/free-elevenlabs/free-elevenlabs
cd free-elevenlabs
uv sync --extra local --extra mcp
uv run pytest
uv run pyright
```

Python 3.10+. The codebase is pyright-strict; please keep it that way.

## Adding a provider

1. Implement the `Provider` protocol in `src/free_elevenlabs/providers/yourprovider.py`
   (see `providers/base.py` for the contract and error taxonomy).
2. Register it in `src/free_elevenlabs/app.py`.
3. Add contract tests with a mocked transport in `tests/test_providers_contract.py`.
4. Document the free tier in the README math table **with a source link and verification date**,
   and the commercial-rights label in `docs/commercial-rights.md`.

### Provider rules (non-negotiable)

- **Legitimate supply only.** BYOK free tiers and local models. No shared key pools, no
  multi-accounting, no circumvention of provider limits or access controls.
- **Published quotas only.** Headline numbers must be sums of published recurring allowances,
  with arithmetic shown.
- **Rights labeled, never hidden.** Every voice carries an accurate commercial-rights label.
- **Hard stop.** Your provider's `monthly_free_chars` must reflect the real free limit so the
  ledger can protect users from surprise bills.

## Adding voices

Curated voice lists live at the top of each provider module. Include language, gender, and an
accurate rights label. For Piper, name the voice's license.

## Pull requests

- One logical change per PR.
- Tests for new behavior; adversarial cases welcome (oversized input, SSML injection, quota edges).
- `uv run pytest` and `uv run pyright` must pass.

## Reporting provider changes

Free tiers change constantly. If a provider cuts a quota or changes terms, open an issue with a
source link — keeping the math honest is a feature.

"""Regression 001: Kokoro Mandarin voice could never synthesize.

Bug: the Kokoro provider mapped zh-CN to the espeak language code "zh",
which espeak-ng does not support (Mandarin is "cmn"). Pinning
``kokoro:zf_xiaobei`` therefore always failed with
``language "zh" is not supported by the espeak backend``; router failover
masked it, so the catalog advertised a voice that could never succeed.

Fix: map zh-CN to "cmn" and pin every catalog language to an
espeak-supported code (espeak-ng codes are not BCP-47: French needs
"fr-fr", not "fr").

The supported set below is espeak-ng's voice list as reported by
``phonemizer``'s ``EspeakBackend.supported_languages()`` — the backend
kokoro-onnx phonemizes through. It is embedded so this test stays
unit-level: no kokoro-onnx install and no model download required.
Regenerate it if the bundled espeak-ng version changes.
"""

from __future__ import annotations

from pathlib import Path

from free_elevenlabs.providers.kokoro import _LANG_MAP, KokoroProvider

ESPEAK_SUPPORTED: frozenset[str] = frozenset(
    {
        "af", "am", "an", "ar", "as", "az", "ba", "be", "bg", "bn", "bpy", "bs",
        "ca", "ca-ba", "ca-nw", "ca-va", "chr-US-Qaaa-x-west", "cmn",
        "cmn-latn-pinyin", "cs", "cv", "cy", "da", "de", "el", "en-029",
        "en-gb", "en-gb-scotland", "en-gb-x-gbclan", "en-gb-x-gbcwmd",
        "en-gb-x-rp", "en-shaw", "en-us", "en-us-nyc", "eo", "es", "es-419",
        "et", "eu", "fa", "fa-latn", "fi", "fo", "fr-be", "fr-ch", "fr-fr",
        "ga", "gd", "gn", "grc", "gu", "hak", "haw", "he", "hi", "hr", "ht",
        "hu", "hy", "hyw", "ia", "id", "io", "is", "it", "ja", "jbo", "ka",
        "kaa", "kk", "kl", "kn", "ko", "kok", "ku", "ky", "la", "lb", "lfn",
        "lt", "ltg", "lv", "mi", "mk", "ml", "mr", "ms", "mt", "mto", "my",
        "nb", "nci", "ne", "nl", "nog", "om", "or", "pa", "pap", "piqd",
        "pl", "pt", "pt-br", "py", "qdb", "qu", "quc", "qya", "ro", "ru",
        "ru-cl", "ru-lv", "sd", "shn", "si", "sjn", "sk", "sl", "smj", "sq",
        "sr", "sv", "sw", "ta", "te", "th", "ti", "tk", "tn", "tr", "tt",
        "ug", "uk", "ur", "uz", "vi", "vi-vn-x-central", "vi-vn-x-south",
        "xex", "yue",
    }
)


def test_every_kokoro_voice_maps_to_supported_espeak_language() -> None:
    provider = KokoroProvider(Path("."))
    for voice in provider.voices():
        assert voice.language in _LANG_MAP, (
            f"{voice.id}: language {voice.language} has no espeak mapping "
            "and would silently fall back to en-us"
        )
        espeak_code = _LANG_MAP[voice.language]
        assert espeak_code in ESPEAK_SUPPORTED, (
            f"{voice.id}: espeak code {espeak_code!r} for {voice.language} "
            "is not supported by espeak-ng; pinned synthesis would fail"
        )


def test_lang_map_values_all_supported() -> None:
    unsupported = {code for code in _LANG_MAP.values() if code not in ESPEAK_SUPPORTED}
    assert not unsupported, f"unsupported espeak codes in _LANG_MAP: {sorted(unsupported)}"


def test_mandarin_uses_cmn_not_zh() -> None:
    assert _LANG_MAP["zh-CN"] == "cmn"
    assert "zh" not in _LANG_MAP.values()

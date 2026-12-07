"""HTTP surface tests: OpenAI compatibility, auth, adversarial inputs."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from free_elevenlabs.config import Settings
from free_elevenlabs.quota import QuotaLedger
from free_elevenlabs.router import Router
from free_elevenlabs.server import create_app, extract_plain_text
from tests.conftest import FakeProvider, make_voice


def _make_client(tmp_path: Path, api_key: str = "", max_chars: int = 100_000) -> TestClient:
    settings = Settings(
        api_key=api_key,
        quota_file=tmp_path / "quota.json",
        model_dir=tmp_path / "models",
        max_input_chars=max_chars,
    )
    cloud = FakeProvider("cloud", [make_voice("cloud", "CloudVoice")], limit=1000)
    local = FakeProvider("local", [make_voice("local", "LocalVoice", tier=3)], limit=None)
    # Register OpenAI-alias-compatible voices via edge-like provider name:
    edge = FakeProvider(
        "edge", [make_voice("edge", "en-US-AriaNeural", tier=2)], limit=None
    )
    router = Router(
        [cloud, edge, local],  # type: ignore[list-item]
        QuotaLedger(settings.quota_file),
        provider_order=("cloud", "edge", "local"),
    )
    return TestClient(create_app(settings, router))


def test_speech_happy_path_openai_shape(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.post(
        "/v1/audio/speech",
        json={"model": "tts-1", "input": "hello world", "voice": "alloy"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("audio/mpeg")
    assert response.headers["x-freeelevenlabs-provider"] == "edge"
    assert response.headers["x-freeelevenlabs-commercial-rights"] == "allowed"
    assert response.content.startswith(b"FAKE-AUDIO:")


def test_speech_pinned_model(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.post(
        "/v1/audio/speech",
        json={"model": "cloud", "input": "hi", "voice": "cloud:CloudVoice"},
    )
    assert response.status_code == 200
    assert response.headers["x-freeelevenlabs-provider"] == "cloud"


def test_unknown_voice_rejected(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.post(
        "/v1/audio/speech", json={"model": "tts-1", "input": "hi", "voice": "nope"}
    )
    assert response.status_code == 400


def test_unknown_model_rejected(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.post(
        "/v1/audio/speech", json={"model": "gpt-99", "input": "hi", "voice": "alloy"}
    )
    assert response.status_code == 400


def test_unsupported_format_rejected(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.post(
        "/v1/audio/speech",
        json={"model": "tts-1", "input": "hi", "voice": "alloy", "response_format": "aiff"},
    )
    assert response.status_code == 400


def test_oversized_input_rejected_413(tmp_path: Path) -> None:
    client = _make_client(tmp_path, max_chars=10)
    response = client.post(
        "/v1/audio/speech",
        json={"model": "tts-1", "input": "x" * 11, "voice": "alloy"},
    )
    assert response.status_code == 413


def test_malformed_json_rejected(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.post(
        "/v1/audio/speech", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422


def test_empty_input_rejected(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.post(
        "/v1/audio/speech", json={"model": "tts-1", "input": "", "voice": "alloy"}
    )
    assert response.status_code == 422


def test_ssml_injection_reduced_to_text(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    payload = '<speak><audio src="https://evil.example/x.mp3"/>Hello there</speak>'
    response = client.post(
        "/v1/audio/speech", json={"model": "tts-1", "input": payload, "voice": "alloy"}
    )
    assert response.status_code == 200
    # Fake provider echoes first 16 chars of the text it received.
    assert b"evil" not in response.content
    assert b"Hello" in response.content


def test_extract_plain_text_strips_ssml() -> None:
    assert extract_plain_text('<speak>Hi <break time="1s"/>there</speak>') == "Hi there"
    assert extract_plain_text("plain <3 text") == "plain <3 text"


def test_auth_enforced_when_key_set(tmp_path: Path) -> None:
    client = _make_client(tmp_path, api_key="secret-key")
    body = {"model": "tts-1", "input": "hi", "voice": "alloy"}
    assert client.post("/v1/audio/speech", json=body).status_code == 401
    ok = client.post(
        "/v1/audio/speech", json=body, headers={"Authorization": "Bearer secret-key"}
    )
    assert ok.status_code == 200


def test_non_loopback_bind_requires_key() -> None:
    settings = Settings(host="0.0.0.0", api_key="")
    assert settings.validate_bind() is not None
    settings_ok = Settings(host="0.0.0.0", api_key="k")
    assert settings_ok.validate_bind() is None
    assert Settings(host="127.0.0.1", api_key="").validate_bind() is None


def test_voices_endpoint_lists_rights(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.get("/v1/audio/voices")
    assert response.status_code == 200
    voices = response.json()["data"]
    assert any(v["id"] == "edge:en-US-AriaNeural" for v in voices)
    assert all("commercial_rights" in v for v in voices)


def test_models_endpoint(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    ids = [m["id"] for m in client.get("/v1/models").json()["data"]]
    assert "tts-1" in ids and "cloud" in ids


def test_health_endpoint(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["headline"]["total_chars_per_month"] == 5_500_000
    providers = {p["provider"]: p for p in body["providers"]}
    assert providers["cloud"]["quota_limit"] == 1000


def test_status_page_renders(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.get("/")
    assert response.status_code == 200
    assert "5,500,000" in response.text
    assert "Not affiliated with or endorsed by ElevenLabs" in response.text


def test_speed_clamped(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.post(
        "/v1/audio/speech",
        json={"model": "tts-1", "input": "hi", "voice": "alloy", "speed": 99.0},
    )
    assert response.status_code == 200


def test_speech_srt_response_format(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.post(
        "/v1/audio/speech",
        json={
            "model": "tts-1",
            "input": "Hello world. Second sentence here.",
            "voice": "alloy",
            "response_format": "srt",
        },
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-subrip")
    assert response.headers["x-freeelevenlabs-timing-source"] == "estimated"
    assert response.text.startswith("1\n00:00:00,000 --> ")
    assert "Hello world." in response.text
    assert "Second sentence here." in response.text


def test_speech_vtt_response_format(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.post(
        "/v1/audio/speech",
        json={"model": "tts-1", "input": "Hi there.", "voice": "alloy", "response_format": "vtt"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/vtt")
    assert response.text.startswith("WEBVTT\n\n00:00:00.000 --> ")


def test_speech_timestamps_json(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.post(
        "/v1/audio/speech",
        json={
            "model": "tts-1",
            "input": "One. Two.",
            "voice": "alloy",
            "timestamps": True,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["timing_source"] == "estimated"
    assert body["audio_base64"]
    segments = body["segments"]
    assert [s["text"] for s in segments] == ["One.", "Two."]
    assert segments[0]["start"] == 0.0
    assert segments[-1]["end"] == body["duration_seconds"]


def test_speech_audio_behavior_unchanged(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    response = client.post(
        "/v1/audio/speech",
        json={"model": "tts-1", "input": "plain audio", "voice": "alloy"},
    )
    assert response.status_code == 200
    assert response.content.startswith(b"FAKE-AUDIO:")
    assert "x-freeelevenlabs-timing-source" not in response.headers


@pytest.mark.parametrize("path", ["/v1/audio/speech", "/v1/audio/voices", "/v1/models"])
def test_auth_covers_all_v1(tmp_path: Path, path: str) -> None:
    client = _make_client(tmp_path, api_key="k")
    if path.endswith("speech"):
        assert client.post(path, json={"input": "hi"}).status_code == 401
    else:
        assert client.get(path).status_code == 401

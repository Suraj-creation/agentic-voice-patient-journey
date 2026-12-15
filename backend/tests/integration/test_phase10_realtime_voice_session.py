import logging
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings

SECRET = "ek_test_super_secret_value"


class _FakeResponse:
    status_code = 200

    def json(self) -> dict[str, Any]:
        return {"value": SECRET, "expires_at": 1797289368, "session": {}}


@pytest.fixture()
def realtime_env(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    monkeypatch.setenv("VOICE_PROVIDER", "azure_realtime")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example-resource.openai.azure.com/")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "server-side-api-key")
    monkeypatch.setenv("AZURE_OPENAI_REALTIME_DEPLOYMENT", "gpt-realtime")
    get_settings.cache_clear()
    calls: list[dict[str, Any]] = []

    def fake_post(url: str, **kwargs: Any) -> _FakeResponse:
        calls.append({"url": url, **kwargs})
        return _FakeResponse()

    monkeypatch.setattr(httpx, "post", fake_post)
    return calls


def _patient(client: TestClient, name: str) -> dict[str, str]:
    token = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{name}@example.com",
            "password": "Password123!",
            "full_name": name.title(),
        },
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    client.post(
        "/api/v1/patients",
        headers=headers,
        json={"first_name": name.title(), "last_name": "Rt", "preferred_language": "en"},
    )
    return headers


def _grant(client: TestClient, headers: dict[str, str]) -> None:
    notice = client.get("/api/v1/assistant/voice/consent", headers=headers).json()
    assert "Microsoft Azure OpenAI" in notice["notice"]
    assert "does not store your audio" in notice["notice"]
    ok = client.put(
        "/api/v1/assistant/voice/consent",
        headers=headers,
        json={"notice_id": notice["notice_id"], "granted": True},
    )
    assert ok.status_code == 200


def _conversation(client: TestClient, headers: dict[str, str]) -> str:
    return client.post("/api/v1/assistant/conversations", headers=headers, json={}).json()["id"]


def test_realtime_session_requires_consent_and_ownership(
    client: TestClient, realtime_env: list[dict[str, Any]]
) -> None:
    alice = _patient(client, "alice")
    bob = _patient(client, "bob")
    conv = _conversation(client, alice)
    url = "/api/v1/assistant/voice/realtime-session"

    assert client.post(url, headers=alice, json={"conversation_id": conv}).status_code == 403
    _grant(client, alice)
    _grant(client, bob)
    assert client.post(url, headers=bob, json={"conversation_id": conv}).status_code == 403
    assert client.post(url, json={"conversation_id": conv}).status_code == 401
    assert realtime_env == []  # nothing was minted for rejected requests


def test_realtime_session_returns_fields_sends_server_side_config_and_never_logs_secret(
    client: TestClient, realtime_env: list[dict[str, Any]], caplog: pytest.LogCaptureFixture
) -> None:
    alice = _patient(client, "alice")
    _grant(client, alice)
    conv = _conversation(client, alice)
    with caplog.at_level(logging.DEBUG):
        res = client.post(
            "/api/v1/assistant/voice/realtime-session",
            headers=alice,
            json={"conversation_id": conv},
        )
    assert res.status_code == 200
    assert res.json() == {
        "client_secret": SECRET,
        "expires_at": 1797289368,
        "webrtc_url": "https://example-resource.openai.azure.com/openai/v1/realtime/calls",
        "model": "gpt-realtime",
    }
    assert SECRET not in caplog.text and "server-side-api-key" not in caplog.text

    (call,) = realtime_env
    assert call["url"].endswith("/openai/v1/realtime/client_secrets")
    assert call["headers"] == {"api-key": "server-side-api-key"}
    assert call["timeout"] > 0
    session = call["json"]["session"]
    assert session["type"] == "realtime" and session["model"] == "gpt-realtime"
    assert session["tool_choice"] == "required"
    assert [t["name"] for t in session["tools"]] == ["patient_agent_turn"]
    assert "exact words" in session["instructions"] and "word for word" in session["instructions"]
    assert session["audio"]["input"]["turn_detection"] == {
        "type": "semantic_vad",
        "eagerness": "low",
        "create_response": True,
        "interrupt_response": True,
    }
    assert session["audio"]["input"]["transcription"]["model"] == "whisper-1"
    assert session["audio"]["output"]["voice"] == "alloy"


def test_realtime_session_disabled_unless_provider_enabled_and_upstream_errors_are_safe(
    client: TestClient, realtime_env: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    alice = _patient(client, "alice")
    _grant(client, alice)
    conv = _conversation(client, alice)
    url = "/api/v1/assistant/voice/realtime-session"

    def failing_post(*_a: Any, **_k: Any) -> Any:
        raise httpx.ConnectTimeout("boom: server-side-api-key")

    monkeypatch.setattr(httpx, "post", failing_post)
    res = client.post(url, headers=alice, json={"conversation_id": conv})
    assert res.status_code == 503 and "server-side-api-key" not in res.text

    monkeypatch.setenv("VOICE_PROVIDER", "mock")
    get_settings.cache_clear()
    # notice text changed with the provider, so consent must be re-granted first
    assert client.post(url, headers=alice, json={"conversation_id": conv}).status_code == 403
    _grant_mock = client.get("/api/v1/assistant/voice/consent", headers=alice).json()
    client.put(
        "/api/v1/assistant/voice/consent",
        headers=alice,
        json={"notice_id": _grant_mock["notice_id"], "granted": True},
    )
    assert client.post(url, headers=alice, json={"conversation_id": conv}).status_code == 409


def test_tests_never_inherit_dotenv_providers() -> None:
    """The developer's .env selects Azure; the autouse fixture must force offline providers."""
    settings = get_settings()
    assert settings.LLM_PROVIDER == "mock"
    assert settings.VOICE_PROVIDER == "mock"

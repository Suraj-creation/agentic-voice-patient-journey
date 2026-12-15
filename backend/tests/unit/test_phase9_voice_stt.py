import base64
import json
from datetime import date, time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.core.security import hash_password
from app.modules.ai_assistant.voice.factory import get_stt_provider
from app.modules.ai_assistant.voice.providers import (
    AzureOpenAISTTProvider,
    OpenAISTTProvider,
)
from app.modules.appointments.models import Appointment
from app.modules.auth.models import User, UserRole


def _encode_mock_speech(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


def test_stt_factory_requires_dedicated_deployment_and_handles_timeouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VOICE_PROVIDER", "azure_openai")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com/")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "test-azure-voice-key")
    monkeypatch.setenv("AZURE_OPENAI_STT_DEPLOYMENT", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(ExternalServiceError):
            get_stt_provider()
    finally:
        get_settings.cache_clear()

    monkeypatch.setenv("VOICE_PROVIDER", "azure_openai")
    monkeypatch.setenv("AZURE_OPENAI_STT_DEPLOYMENT", "whisper-deploy")
    get_settings.cache_clear()
    try:
        provider = get_stt_provider()
        assert isinstance(provider, AzureOpenAISTTProvider)
    finally:
        get_settings.cache_clear()

    # Fake OpenAI STT client verifies structured transcription and timeout behavior
    fake_client = SimpleNamespace(
        audio=SimpleNamespace(
            transcriptions=SimpleNamespace(
                create=lambda **_kwargs: SimpleNamespace(
                    text="Show me cardiologists", language="en"
                )
            )
        )
    )
    stt = OpenAISTTProvider(api_key="test-key", client=fake_client)
    res = stt.transcribe(audio_bytes=b"RIFF....WAVEfmt ", mime_type="audio/wav")
    assert res.text == "Show me cardiologists"
    assert res.detected_language == "en"
    assert res.needs_clarification is False

    def _slow_create(**_kwargs):
        import time as pytime

        pytime.sleep(0.2)
        return SimpleNamespace(text="delayed", language="en")

    slow_stt = OpenAISTTProvider(
        api_key="test-key",
        timeout_seconds=0.02,
        client=SimpleNamespace(
            audio=SimpleNamespace(transcriptions=SimpleNamespace(create=_slow_create))
        ),
    )
    with pytest.raises(ExternalServiceError):
        slow_stt.transcribe(audio_bytes=b"RIFF....WAVEfmt ", mime_type="audio/wav")


def test_voice_endpoints_transcribe_clarify_low_confidence_and_rbac(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VOICE_PROVIDER", "mock")
    get_settings.cache_clear()

    admin = User(
        email="admin.voice@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Admin Voice",
        role=UserRole.ADMIN,
    )
    db_session.add(admin)
    db_session.commit()
    admin_tok = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "admin.voice@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]
    admin_h = {"Authorization": f"Bearer {admin_tok}"}

    dept = client.post(
        "/api/v1/departments", headers=admin_h, json={"code": "CARD", "name": "Cardiology"}
    ).json()
    doc = client.post(
        "/api/v1/doctors",
        headers=admin_h,
        json={
            "doctor_code": "DOC-V1",
            "department_id": dept["id"],
            "full_name": "Dr. Sharma",
            "specialisation": "Cardiology",
        },
    ).json()
    friday = date(2026, 12, 18)
    client.post(
        f"/api/v1/doctors/{doc['id']}/availability",
        headers=admin_h,
        json={
            "doctor_id": doc["id"],
            "day_of_week": friday.weekday(),
            "start_time": time(10, 0).isoformat(),
            "end_time": time(12, 0).isoformat(),
            "slot_duration_minutes": 60,
        },
    )

    tok_a = client.post(
        "/api/v1/auth/register",
        json={"email": "alice.v@example.com", "password": "Password123!", "full_name": "Alice V"},
    ).json()["access_token"]
    tok_b = client.post(
        "/api/v1/auth/register",
        json={"email": "bob.v@example.com", "password": "Password123!", "full_name": "Bob V"},
    ).json()["access_token"]
    alice_h = {"Authorization": f"Bearer {tok_a}"}
    bob_h = {"Authorization": f"Bearer {tok_b}"}

    client.post(
        "/api/v1/patients",
        headers=alice_h,
        json={"first_name": "Alice", "last_name": "V", "preferred_language": "en"},
    )
    client.post(
        "/api/v1/patients",
        headers=bob_h,
        json={"first_name": "Bob", "last_name": "V", "preferred_language": "en"},
    )

    conv_id = client.post(
        "/api/v1/assistant/conversations",
        headers=alice_h,
        json={"language": "en"},
    ).json()["id"]

    consent_url = "/api/v1/assistant/voice/consent"
    assert client.get(consent_url).status_code == 401
    assert client.get(consent_url, headers=admin_h).status_code == 403
    notice = client.get(consent_url, headers=alice_h).json()
    assert notice["granted"] is False
    assert (
        client.put(
            consent_url, headers=alice_h, json={"notice_id": "0" * 64, "granted": True}
        ).status_code
        == 409
    )

    # RBAC checks: staff & cross-patient voice requests rejected (403)
    b64_hi = _encode_mock_speech({"transcript": "कार्डियोलॉजिस्ट डॉक्टर दिखाएं", "confidence": 0.94})
    audio = {"audio_base64": b64_hi, "mime_type": "application/json"}
    assert (
        client.post("/api/v1/assistant/voice/transcribe", headers=alice_h, json=audio).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/assistant/conversations/{conv_id}/voice", headers=alice_h, json=audio
        ).status_code
        == 403
    )
    for headers in (alice_h, bob_h):
        grant = client.put(
            consent_url, headers=headers, json={"notice_id": notice["notice_id"], "granted": True}
        )
        assert grant.json()["granted"] is True
    with monkeypatch.context() as changed_notice:
        changed_notice.setattr(get_settings(), "VOICE_CONSENT_REVISION", "policy-v2")
        assert client.get(consent_url, headers=alice_h).json()["granted"] is False
        assert (
            client.post(
                "/api/v1/assistant/voice/transcribe", headers=alice_h, json=audio
            ).status_code
            == 403
        )
    assert (
        client.post(
            "/api/v1/assistant/voice/transcribe",
            headers=admin_h,
            json={"audio_base64": b64_hi, "mime_type": "application/json"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/assistant/conversations/{conv_id}/voice",
            headers=bob_h,
            json={"audio_base64": b64_hi, "mime_type": "application/json"},
        ).status_code
        == 403
    )

    # Transcribe-only endpoint detects Hindi text accurately
    tr_resp = client.post(
        "/api/v1/assistant/voice/transcribe",
        headers=alice_h,
        json={"audio_base64": b64_hi, "mime_type": "application/json"},
    )
    assert tr_resp.status_code == 200
    assert tr_resp.json()["detected_language"] == "hi"
    assert tr_resp.json()["needs_clarification"] is False

    # Bad MIME type rejected cleanly (422)
    bad_mime = client.post(
        "/api/v1/assistant/voice/transcribe",
        headers=alice_h,
        json={"audio_base64": b64_hi, "mime_type": "text/plain"},
    )
    assert bad_mime.status_code == 422

    # Voice Turn 1: Patient speaks booking request -> stages pending proposal, no DB booking yet
    v1 = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/voice",
        headers=alice_h,
        json={
            "audio_base64": _encode_mock_speech(
                {
                    "transcript": "Book an appointment with Dr. Sharma on 2026-12-18 at 11 AM.",
                    "confidence": 0.96,
                    "language": "en",
                }
            ),
            "mime_type": "application/json",
            "language": "en",
        },
    )
    assert v1.status_code == 201
    v1_body = v1.json()
    assert v1_body["turn"]["assistant_message"]["action_proposal"]["status"] == "pending"
    assert len(v1_body["turn"]["activity_status"]) >= 1
    assert db_session.scalars(select(Appointment)).all() == []

    # Scenario H: Low speech confidence ("Yes, book it.") must clarify & NEVER confirm booking!
    v_low = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/voice",
        headers=alice_h,
        json={
            "audio_base64": _encode_mock_speech(
                {"transcript": "Yes, book it.", "confidence": 0.31, "language": "en"}
            ),
            "mime_type": "application/json",
            "language": "en",
        },
    )
    assert v_low.status_code == 201
    assert v_low.json()["voice_clarification_required"] is True
    assert v_low.json()["turn"] is None
    assert v_low.json()["clarification_message"]
    assert db_session.scalars(select(Appointment)).all() == []

    # High-confidence spoken confirmation executes booking safely
    v_ok = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/voice",
        headers=alice_h,
        json={
            "audio_base64": _encode_mock_speech(
                {"transcript": "Yes, book it.", "confidence": 0.95, "language": "en"}
            ),
            "mime_type": "application/json",
            "language": "en",
        },
    )
    assert v_ok.status_code == 201
    assert v_ok.json()["voice_clarification_required"] is False
    assert len(db_session.scalars(select(Appointment)).all()) == 1

    revoked = client.put(
        consent_url, headers=alice_h, json={"notice_id": notice["notice_id"], "granted": False}
    )
    assert revoked.json()["granted"] is False
    assert client.get(consent_url, headers=bob_h).json()["granted"] is True
    assert (
        client.post("/api/v1/assistant/voice/transcribe", headers=alice_h, json=audio).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/assistant/conversations/{conv_id}/messages", headers=alice_h
        ).status_code
        == 200
    )

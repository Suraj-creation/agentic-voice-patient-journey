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
from app.modules.ai_assistant.voice.factory import get_tts_provider
from app.modules.ai_assistant.voice.providers import (
    AzureOpenAITTSProvider,
    OpenAITTSProvider,
)
from app.modules.appointments.models import Appointment
from app.modules.auth.models import User, UserRole


def _encode_mock_speech(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


def test_tts_factory_requires_dedicated_deployment_and_synthesizes_mp3(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VOICE_PROVIDER", "azure_openai")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com/")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "test-azure-voice-key")
    monkeypatch.setenv("AZURE_OPENAI_TTS_DEPLOYMENT", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(ExternalServiceError):
            get_tts_provider()
    finally:
        get_settings.cache_clear()

    monkeypatch.setenv("VOICE_PROVIDER", "azure_openai")
    monkeypatch.setenv("AZURE_OPENAI_TTS_DEPLOYMENT", "tts-hd-deploy")
    get_settings.cache_clear()
    try:
        provider = get_tts_provider()
        assert isinstance(provider, AzureOpenAITTSProvider)
    finally:
        get_settings.cache_clear()

    fake_audio_bytes = b"ID3\x04fake-mp3-audio-payload"
    fake_client = SimpleNamespace(
        audio=SimpleNamespace(
            speech=SimpleNamespace(
                create=lambda **_kwargs: SimpleNamespace(read=lambda: fake_audio_bytes)
            )
        )
    )
    tts = OpenAITTSProvider(api_key="test-key", client=fake_client)
    res = tts.synthesize(text="Your appointment is confirmed.", language="hi")
    assert res.content_type == "audio/mpeg"
    assert base64.b64decode(res.audio_base64) == fake_audio_bytes
    assert res.language == "hi"
    assert res.duration_estimate_ms and res.duration_estimate_ms >= 400

    def _slow_tts(**_kwargs):
        import time as pytime

        pytime.sleep(0.2)
        return SimpleNamespace(read=lambda: fake_audio_bytes)

    slow_tts = OpenAITTSProvider(
        api_key="test-key",
        timeout_seconds=0.02,
        client=SimpleNamespace(audio=SimpleNamespace(speech=SimpleNamespace(create=_slow_tts))),
    )
    with pytest.raises(ExternalServiceError):
        slow_tts.synthesize(text="Hello", language="en")


def test_scenario_i_multilingual_voice_hindi_kannada_bengali_and_tts_endpoint(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VOICE_PROVIDER", "mock")
    get_settings.cache_clear()

    admin = User(
        email="admin.tts@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Admin TTS",
        role=UserRole.ADMIN,
    )
    db_session.add(admin)
    db_session.commit()
    admin_tok = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "admin.tts@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]
    admin_h = {"Authorization": f"Bearer {admin_tok}"}

    cardio = client.post(
        "/api/v1/departments", headers=admin_h, json={"code": "CARD", "name": "Cardiology"}
    ).json()
    neuro = client.post(
        "/api/v1/departments", headers=admin_h, json={"code": "NEUR", "name": "Neurology"}
    ).json()
    dr_sharma = client.post(
        "/api/v1/doctors",
        headers=admin_h,
        json={
            "doctor_code": "DOC-TTS1",
            "department_id": cardio["id"],
            "full_name": "Dr. Sharma",
            "specialisation": "Cardiology",
        },
    ).json()
    dr_rao = client.post(
        "/api/v1/doctors",
        headers=admin_h,
        json={
            "doctor_code": "DOC-TTS2",
            "department_id": neuro["id"],
            "full_name": "Dr. Rao",
            "specialisation": "Neurology",
        },
    ).json()

    friday = date(2026, 12, 18)
    for d in (dr_sharma, dr_rao):
        client.post(
            f"/api/v1/doctors/{d['id']}/availability",
            headers=admin_h,
            json={
                "doctor_id": d["id"],
                "day_of_week": friday.weekday(),
                "start_time": time(10, 0).isoformat(),
                "end_time": time(12, 0).isoformat(),
                "slot_duration_minutes": 60,
            },
        )

    pat_tok = client.post(
        "/api/v1/auth/register",
        json={"email": "kavya.tts@example.com", "password": "Password123!", "full_name": "Kavya"},
    ).json()["access_token"]
    pat_h = {"Authorization": f"Bearer {pat_tok}"}
    client.post(
        "/api/v1/patients",
        headers=pat_h,
        json={"first_name": "Kavya", "last_name": "M", "preferred_language": "hi"},
    )

    conv_id = client.post(
        "/api/v1/assistant/conversations",
        headers=pat_h,
        json={"language": "hi"},
    ).json()["id"]

    # Standalone TTS endpoint works for patients & enforces RBAC for staff
    assert (
        client.post(
            "/api/v1/assistant/voice/synthesize",
            headers=admin_h,
            json={"text": "Hello", "language": "en"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/assistant/voice/synthesize",
            headers=pat_h,
            json={"text": "Hello"},
        ).status_code
        == 403
    )
    consent_url = "/api/v1/assistant/voice/consent"
    notice = client.get(consent_url, headers=pat_h).json()
    assert (
        client.put(
            consent_url,
            headers=pat_h,
            json={"notice_id": notice["notice_id"], "granted": True},
        ).json()["granted"]
        is True
    )
    synth = client.post(
        "/api/v1/assistant/voice/synthesize",
        headers=pat_h,
        json={"text": "अपॉइंटमेंट उपलब्ध है।", "language": "hi"},
    )
    assert synth.status_code == 200
    assert synth.json()["language"] == "hi"
    assert synth.json()["audio_base64"]

    # Hindi voice booking -> stages proposal + synthesizes Hindi assistant_audio
    v_hi = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/voice",
        headers=pat_h,
        json={
            "audio_base64": _encode_mock_speech(
                {
                    "transcript": "18 दिसंबर 2026 11 AM को डॉ. शर्मा के साथ अपॉइंटमेंट बुक करें",
                    "confidence": 0.94,
                    "language": "hi",
                }
            ),
            "mime_type": "application/json",
            "language": "hi",
            "synthesize_audio": True,
        },
    )
    assert v_hi.status_code == 201
    hi_body = v_hi.json()
    assert hi_body["assistant_audio"] is not None
    assert hi_body["assistant_audio"]["language"] == "hi"
    assert hi_body["turn"]["assistant_message"]["action_proposal"]["status"] == "pending"

    # Hindi voice confirmation -> executes appointment booking
    v_hi_confirm = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/voice",
        headers=pat_h,
        json={
            "audio_base64": _encode_mock_speech(
                {"transcript": "हाँ, बुक करें", "confidence": 0.95, "language": "hi"}
            ),
            "mime_type": "application/json",
            "language": "hi",
        },
    )
    assert v_hi_confirm.status_code == 201
    assert len(db_session.scalars(select(Appointment)).all()) == 1

    # Kannada language context + question works seamlessly with TTS output
    v_kn = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/voice",
        headers=pat_h,
        json={
            "audio_base64": _encode_mock_speech(
                {"transcript": "ಹೃದ್ರೋಗ ವಿಭಾಗ ಎಲ್ಲಿದೆ?", "confidence": 0.93, "language": "kn"}
            ),
            "mime_type": "application/json",
            "language": "kn",
        },
    )
    assert v_kn.status_code == 201
    assert v_kn.json()["assistant_audio"]["language"] == "kn"
    assert "2nd floor" in v_kn.json()["turn"]["assistant_message"]["content"]

    # Bengali voice booking -> stages & confirms Dr. Rao at 10 AM on Dec 18
    v_bn = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/voice",
        headers=pat_h,
        json={
            "audio_base64": _encode_mock_speech(
                {
                    "transcript": "18 ডিসেম্বর 2026 10 AM ডা. রাও এর সাথে অ্যাপয়েন্টমেন্ট বুক করুন",
                    "confidence": 0.92,
                    "language": "bn",
                }
            ),
            "mime_type": "application/json",
            "language": "bn",
        },
    )
    assert v_bn.status_code == 201
    assert v_bn.json()["assistant_audio"]["language"] == "bn"
    assert v_bn.json()["turn"]["assistant_message"]["action_proposal"]["status"] == "pending"

    v_bn_confirm = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/voice",
        headers=pat_h,
        json={
            "audio_base64": _encode_mock_speech(
                {"transcript": "হ্যাঁ", "confidence": 0.95, "language": "bn"}
            ),
            "mime_type": "application/json",
            "language": "bn",
        },
    )
    assert v_bn_confirm.status_code == 201
    assert len(db_session.scalars(select(Appointment)).all()) == 2

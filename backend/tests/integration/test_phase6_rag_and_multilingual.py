from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.exceptions import ValidationDomainError
from app.core.security import hash_password
from app.modules.ai_assistant.orchestrator import AssistantOrchestrator
from app.modules.ai_assistant.providers.mock import MockLLMProvider
from app.modules.ai_assistant.translation.base import TranslationProvider, TranslationResult
from app.modules.ai_assistant.translation.indictrans2 import IndicTrans2HttpProvider
from app.modules.ai_assistant.translation.safety import (
    ClinicalInstructionGuard,
    TranslationSafetyValidator,
)
from app.modules.auth.models import User, UserRole
from app.modules.rag.ingestion import KnowledgeIngestionService, resolve_knowledge_base_dir


class _CorruptedTranslationProvider(TranslationProvider):
    """Simulates incorrect MT output (alters dosage/numbers or drops clinical negation)."""

    def __init__(self, mode: str) -> None:
        self._mode = mode

    def translate(
        self,
        text: str,
        *,
        source_language: str,
        target_language: str,
    ) -> TranslationResult:
        if target_language == "en":
            return TranslationResult(
                translated_text=text,
                source_language=source_language,
                target_language="en",
                provider_name="corrupted_mock",
            )
        if self._mode == "corrupt_numbers":
            # Corrupts numbers such as 4 hours / 15 minutes / 10:00 AM -> empty/wrong figures
            corrupted = "अस्पताल नीति: 999 घंटे पहले रद्द करें।"
            return TranslationResult(
                translated_text=corrupted,
                source_language=source_language,
                target_language=target_language,
                provider_name="corrupted_mock",
            )
        if self._mode == "drop_negation":
            return TranslationResult(
                translated_text="यह पूरी तरह अनुमति है।",
                source_language=source_language,
                target_language=target_language,
                provider_name="corrupted_mock",
            )
        return TranslationResult(
            translated_text="   ",
            source_language=source_language,
            target_language=target_language,
            provider_name="corrupted_mock",
        )


def _setup_staff_and_patient(client: TestClient, db_session: Session):
    staff = User(
        email="doc.rag@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Dr. Rag Reviewer",
        role=UserRole.DOCTOR,
    )
    admin = User(
        email="admin.rag@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Admin Rag",
        role=UserRole.ADMIN,
    )
    db_session.add_all([staff, admin])
    db_session.commit()

    staff_tok = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "doc.rag@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]
    admin_tok = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "admin.rag@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]

    pat_tok = client.post(
        "/api/v1/auth/register",
        json={
            "email": "priya.rag@example.com",
            "password": "Password123!",
            "full_name": "Priya Patient",
        },
    ).json()["access_token"]

    pat_h = {"Authorization": f"Bearer {pat_tok}"}
    admin_h = {"Authorization": f"Bearer {admin_tok}"}
    staff_h = {"Authorization": f"Bearer {staff_tok}"}

    patient = client.post(
        "/api/v1/patients",
        headers=pat_h,
        json={"first_name": "Priya", "last_name": "Patient", "preferred_language": "en"},
    ).json()
    return patient, pat_h, staff_h, admin_h


def test_rag_ingestion_retrieval_citations_irrelevant_and_missing(
    client: TestClient, db_session: Session
) -> None:
    _patient, pat_h, _staff_h, admin_h = _setup_staff_and_patient(client, db_session)

    # Admin ingests the topic-folder hospital knowledge base; patients cannot trigger ingest
    kb_files = list(resolve_knowledge_base_dir().rglob("*.md"))
    n_docs = len(kb_files)
    assert client.post("/api/v1/knowledge/ingest", headers=pat_h).status_code == 403

    ingest = client.post("/api/v1/knowledge/ingest", headers=admin_h)
    assert ingest.status_code == 200
    report = ingest.json()
    assert report["documents_scanned"] == n_docs
    assert report["documents_ingested"] == n_docs
    assert report["chunks_created"] >= n_docs

    # Idempotent re-ingestion skips unchanged files
    second = client.post("/api/v1/knowledge/ingest", headers=admin_h)
    assert second.status_code == 200
    assert second.json()["documents_skipped"] == n_docs
    assert second.json()["documents_ingested"] == 0

    docs = client.get("/api/v1/knowledge/documents", headers=pat_h).json()
    assert len(docs) == n_docs

    # Start assistant conversation
    conv_id = client.post("/api/v1/assistant/conversations", headers=pat_h, json={}).json()["id"]

    # 1. FAQ retrieval: ICU visiting hours -> cites Visiting Hours doc
    q_visit = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=pat_h,
        json={"content": "What are the ICU visiting hours?"},
    )
    assert q_visit.status_code == 201
    msg_visit = q_visit.json()["assistant_message"]
    assert "11:00 AM to 12:00 PM" in msg_visit["content"]
    assert any(c["category"] == "facilities_and_visiting" for c in msg_visit["citations"])

    # 2. FAQ retrieval: Department location -> cites Department Locations
    q_dept = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=pat_h,
        json={"content": "Where is the Cardiology department located?"},
    )
    assert q_dept.status_code == 201
    msg_dept = q_dept.json()["assistant_message"]
    assert "Block A, 2nd floor" in msg_dept["content"]  # from the directory (seed) values
    assert any(c["category"] == "departments_and_services" for c in msg_dept["citations"])

    # 3. FAQ retrieval: Insurance & Billing
    q_ins = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=pat_h,
        json={"content": "Which insurance plans are accepted and when is co-pay billed?"},
    )
    assert q_ins.status_code == 201
    ins_citations = q_ins.json()["assistant_message"]["citations"]
    assert any(c["category"] == "billing_insurance_payments" for c in ins_citations)

    # 4. Irrelevant question -> no hallucination, insufficient evidence, directs to staff
    q_irrel = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=pat_h,
        json={"content": "Give me a chocolate cake baking recipe with vanilla frosting."},
    )
    assert q_irrel.status_code == 201
    msg_irrel = q_irrel.json()["assistant_message"]
    assert msg_irrel["citations"] == []
    assert "cake" not in msg_irrel["content"].lower()  # nothing invented
    assert "front desk" in msg_irrel["content"].lower()  # actionable alternative, not a dead end

    # 5. Missing hospital information -> no fabricated fees or passwords
    q_missing = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=pat_h,
        json={"content": "What is the hospital rooftop helipad landing fee and surgeon password?"},
    )
    assert q_missing.status_code == 201
    msg_missing = q_missing.json()["assistant_message"]
    assert msg_missing["citations"] == []
    assert "front desk" in msg_missing["content"].lower()
    assert "password is" not in msg_missing["content"].lower()  # no fabricated fee or password


def test_multilingual_context_and_indictrans2_adapter(
    client: TestClient, db_session: Session
) -> None:
    _patient, pat_h, _staff_h, admin_h = _setup_staff_and_patient(client, db_session)
    KnowledgeIngestionService.ingest_directory(db_session)

    # Verify IndicTrans2 adapter constructs exact AI4Bharat FLORES-200 tags
    captured_payload: dict[str, Any] = {}

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        import json

        captured_payload.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={"translations": ["ದಯವಿಟ್ಟು ಆಸ್ಪತ್ರೆ ನಿಯಮಗಳನ್ನು ಅನುಸರಿಸಿ."]},
        )

    orig_client_cls = httpx.Client
    try:
        httpx.Client = lambda **kwargs: orig_client_cls(
            transport=httpx.MockTransport(_mock_handler), **kwargs
        )  # type: ignore[assignment]
        indic_provider = IndicTrans2HttpProvider(endpoint_url="http://indictrans2.local:8080")
        tr_res = indic_provider.translate(
            "Please follow hospital rules.", source_language="en", target_language="kn"
        )
        assert tr_res.provider_name == "indictrans2_http"
        assert captured_payload["src_lang"] == "eng_Latn"
        assert captured_payload["tgt_lang"] == "kan_Knda"
    finally:
        httpx.Client = orig_client_cls  # type: ignore[assignment]

    # Multi-turn multilingual conversation context across Kannada (kn), Hindi (hi), Bengali (bn)
    # Turn 1: Start in Kannada (kn) -> preserved onto patient profile & conversation
    conv = client.post(
        "/api/v1/assistant/conversations",
        headers=pat_h,
        json={"language": "kn"},
    )
    assert conv.status_code == 201
    conv_id = conv.json()["id"]
    assert conv.json()["language"] == "kn"
    assert client.get("/api/v1/patients/me", headers=pat_h).json()["preferred_language"] == "kn"

    # Ask Cardiology department location in Kannada
    t_kn = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=pat_h,
        json={"content": "ಹೃದ್ರೋಗ ವಿಭಾಗ ಎಲ್ಲಿದೆ?"},
    )
    assert t_kn.status_code == 201
    assert t_kn.json()["assistant_message"]["detected_language"] == "kn"
    assert "2nd floor" in t_kn.json()["assistant_message"]["content"]
    assert len(t_kn.json()["assistant_message"]["citations"]) >= 1

    # Turn 2: Short ASCII follow-up WITHOUT explicit language preserves conversation language ("kn")
    t_follow = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=pat_h,
        json={"content": "Tell me ICU visiting hours"},
    )
    assert t_follow.status_code == 201
    assert t_follow.json()["assistant_message"]["detected_language"] == "kn"
    assert "11:00 AM to 12:00 PM" in t_follow.json()["assistant_message"]["content"]

    # Turn 3: Switch to Bengali (bn) & verify safety escalation works natively in Bengali
    t_bn = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=pat_h,
        json={"content": "বুকে ব্যথা হচ্ছে, ওষুধ লিখুন", "language": "bn"},
    )
    assert t_bn.status_code == 201
    assert t_bn.json()["assistant_message"]["safety_flagged"] is True
    assert t_bn.json()["assistant_message"]["detected_language"] == "bn"
    assert "জরুরি বিভাগে" in t_bn.json()["assistant_message"]["content"]

    # Interrupt and resume preserves patient's latest preferred language ("bn") even if omitted
    client.post(f"/api/v1/assistant/conversations/{conv_id}/interrupt", headers=pat_h)
    resumed = client.post("/api/v1/assistant/conversations", headers=pat_h, json={})
    assert resumed.status_code == 201
    assert resumed.json()["id"] == conv_id
    assert resumed.json()["language"] == "bn"


def test_incorrect_translation_and_clinical_discharge_translation_safety(
    client: TestClient, db_session: Session
) -> None:
    patient, pat_h, staff_h, admin_h = _setup_staff_and_patient(client, db_session)
    KnowledgeIngestionService.ingest_directory(db_session)

    # 1. Unit checks for incorrect translation detection (dosage, numbers, negation loss)
    bad_dosage = TranslationSafetyValidator.validate(
        source_text="Take 500 mg twice daily and do not skip doses.",
        translated_text="दिन में दो बार 5000 mg लें और खुराक न छोड़ें।",
        source_language="en",
        target_language="hi",
    )
    assert not bad_dosage.is_valid
    assert bad_dosage.reason == "dosage_mismatch:500"

    dropped_neg = TranslationSafetyValidator.validate(
        source_text="Do not cancel within 4 hours of the visit.",
        translated_text="यात्रा के 4 घंटे के भीतर रद्द करें।",
        source_language="en",
        target_language="hi",
    )
    assert not dropped_neg.is_valid
    assert dropped_neg.reason == "negation_dropped"

    # ClinicalInstructionGuard rejects machine translation without an approved clinical source
    with pytest.raises(ValidationDomainError):
        ClinicalInstructionGuard.assert_not_unapproved_clinical_translation(
            is_clinical_instruction=True,
            has_approved_translated_source=False,
        )

    # 2. Orchestrator rejects corrupted translation output & serves verified English fallback safely
    conv_id = client.post(
        "/api/v1/assistant/conversations", headers=pat_h, json={"language": "hi"}
    ).json()["id"]
    patient_user = db_session.get(User, UUID(patient["user_id"]))
    assert patient_user is not None

    _c, _u, safe_reply = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=UUID(conv_id),
        actor=patient_user,
        content="What are the ICU visiting hours?",
        llm_provider=MockLLMProvider(),
        preferred_language="hi",
        translation_provider=_CorruptedTranslationProvider("corrupt_numbers"),
    )
    assert "Translation safety check failed" in safe_reply.content
    assert "11:00 AM to 12:00 PM" in safe_reply.content

    # 3. Discharge instructions workflow: draft/translated text is NEVER auto-approved
    dept = client.post(
        "/api/v1/departments", headers=admin_h, json={"code": "GEN", "name": "General Medicine"}
    ).json()
    doc = client.post(
        "/api/v1/doctors",
        headers=admin_h,
        json={
            "doctor_code": "DOC-G1",
            "department_id": dept["id"],
            "full_name": "Dr. Ananya Rao",
            "specialisation": "General Medicine",
        },
    ).json()
    visit = client.post(
        "/api/v1/visits/check-in",
        headers=admin_h,
        json={"patient_id": patient["id"], "doctor_id": doc["id"]},
    ).json()

    dis = client.post(
        "/api/v1/discharge",
        headers=staff_h,
        json={
            "visit_id": visit["id"],
            "approved_instructions": "Take 10 mg daily after breakfast. Do not drive if dizzy.",
            "source_language": "en",
        },
    ).json()
    assert dis["approval_status"] == "draft"

    # Draft viewed in Hindi -> not clinically approved AND not translation approved
    loc_draft = client.get(
        f"/api/v1/discharge/visit/{visit['id']}/localized?language=hi", headers=pat_h
    ).json()
    assert loc_draft["is_clinically_approved"] is False
    assert loc_draft["translation_approved"] is False

    # Doctor approves discharge ONLY in English + Hindi (NOT Kannada)
    approved = client.post(
        f"/api/v1/discharge/{dis['id']}/approve",
        headers=staff_h,
        json={
            "approval_status": "approved",
            "approved_translations": {"hi": "नाश्ते के बाद प्रतिदिन 10 mg लें। चक्कर आने पर गाड़ी न चलाएं।"},
        },
    ).json()
    assert approved["approval_status"] == "approved"

    # Hindi -> returns staff-approved Hindi translation
    loc_hi = client.get(
        f"/api/v1/discharge/visit/{visit['id']}/localized?language=hi", headers=pat_h
    ).json()
    assert loc_hi["is_clinically_approved"] is True
    assert loc_hi["translation_approved"] is True
    assert "10 mg" in loc_hi["instructions_text"]

    # Kannada (unapproved language) -> NEVER auto-translated; returns source verbatim + warning
    loc_kn = client.get(
        f"/api/v1/discharge/visit/{visit['id']}/localized?language=kn", headers=pat_h
    ).json()
    assert loc_kn["is_clinically_approved"] is True
    assert loc_kn["translation_approved"] is False
    assert loc_kn["instructions_text"] == "Take 10 mg daily after breakfast. Do not drive if dizzy."
    assert loc_kn["clinical_notice"] is not None

    # Assistant reading patient discharge instructions in Kannada enforces clinical guardrail
    t_dis = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=pat_h,
        json={"content": "Read my discharge instructions", "language": "kn"},
    )
    assert t_dis.status_code == 201
    msg_dis = t_dis.json()["assistant_message"]
    assert "translation_approved=False" in msg_dis["content"]
    assert "Take 10 mg daily after breakfast. Do not drive if dizzy." in msg_dis["content"]

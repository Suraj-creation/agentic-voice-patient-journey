"""Phase 11 knowledge base: topic folders, hybrid retrieval, admin endpoints, agent tool."""

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agent.tool_registry import ToolExecutionContext
from app.agent.tools.knowledge_tools import (
    HospitalKnowledgeInput,
    _handle_get_hospital_knowledge,
    suggest_topics,
)
from app.core.config import get_settings
from app.core.exceptions import ValidationDomainError
from app.core.security import hash_password
from app.modules.auth.models import User, UserRole
from app.modules.rag import topics as kb
from app.modules.rag.ingestion import KnowledgeIngestionService, resolve_knowledge_base_dir
from app.modules.rag.retriever import RAGRetriever

EXPECTED_TOPICS = {
    "about_hospital",
    "facilities_and_visiting",
    "emergency_and_urgent_care",
    "registration_and_records",
    "appointments_and_consultations",
    "departments_and_services",
    "nursing_and_inpatient",
    "laboratory_and_diagnostics",
    "pharmacy",
    "billing_insurance_payments",
    "discharge_and_follow_up",
    "patient_rights_and_feedback",
}


@pytest.fixture()
def kb_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A writable copy of the real knowledge base so write/delete tests never touch the repo."""
    target = tmp_path / "kb"
    shutil.copytree(resolve_knowledge_base_dir(), target)
    monkeypatch.setenv("KNOWLEDGE_BASE_DIR", str(target))
    get_settings.cache_clear()
    return target


def _top_topics(db: Session, query: str) -> list[str]:
    citations, _top, ok = RAGRetriever.retrieve(db, query=query)
    return [c.category for c in citations] if ok else []


def _login(client: TestClient, db: Session, role: UserRole, email: str) -> dict[str, str]:
    db.add(
        User(email=email, password_hash=hash_password("StaffPass123!"), full_name="T", role=role)
    )
    db.commit()
    token = client.post(
        "/api/v1/auth/staff/login", json={"email": email, "password": "StaffPass123!"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_topics_listed_and_read() -> None:
    infos = {t.topic: t for t in kb.list_topics()}
    assert EXPECTED_TOPICS <= set(infos)
    for topic in EXPECTED_TOPICS:
        assert infos[topic].documents, topic
        assert sum(d.chars for d in infos[topic].documents) <= 14_000  # ~3,000 tokens
    content = kb.read_topic("facilities_and_visiting")
    assert "11:00 AM to 12:00 PM" in content.text
    assert content.sources and "Visiting Hours and Visitor Rules" in content.sources


def test_department_locations_cover_all_clinical_departments() -> None:
    text = kb.read_topic("departments_and_services").text
    for name in (
        "Cardiology",
        "General Medicine",
        "Orthopedics",
        "Pediatrics",
        "Dermatology",
        "Neurology",
        "ENT",
        "Obstetrics & Gynecology",
        "Ophthalmology",
        "Gastroenterology",
        "Pulmonology",
        "Endocrinology",
        "Nephrology & Urology",
        "Psychiatry",
        "Dental",
        "Physiotherapy & Rehab",
    ):
        assert f"The {name} department is on" in text


@pytest.mark.parametrize(
    ("topic", "filename"),
    [
        ("../etc", "x.md"),
        ("about_hospital", "../secret.md"),
        ("about_hospital", "..\\secret.md"),
        ("about_hospital", "a/b.md"),
        ("about_hospital", "notes.txt"),
        ("About Hospital", "x.md"),
        ("", "x.md"),
        ("about_hospital", ".md"),
    ],
)
def test_path_validation_rejects_bad_names(
    db_session: Session, kb_copy: Path, topic: str, filename: str
) -> None:
    with pytest.raises(ValidationDomainError):
        kb.write_document(db_session, topic, filename, "# X\n\nbody")
    assert not (kb_copy.parent / "secret.md").exists()


def test_admin_endpoints_require_admin_and_reject_traversal(
    client: TestClient, db_session: Session, kb_copy: Path
) -> None:
    nurse = _login(client, db_session, UserRole.NURSE, "nurse.kb@example.com")
    assert client.get("/api/v1/admin/knowledge/topics").status_code == 401
    assert client.get("/api/v1/admin/knowledge/topics", headers=nurse).status_code == 403
    assert (
        client.put(
            "/api/v1/admin/knowledge/pharmacy/x.md", headers=nurse, json={"markdown": "# X\n\nhi"}
        ).status_code
        == 403
    )

    admin = _login(client, db_session, UserRole.ADMIN, "admin.kb@example.com")
    topics = client.get("/api/v1/admin/knowledge/topics", headers=admin).json()
    assert EXPECTED_TOPICS <= {t["topic"] for t in topics}
    first = next(t for t in topics if t["topic"] == "pharmacy")
    assert set(first["documents"][0]) == {"filename", "title", "updated_at", "chars"}

    bad = client.put(
        "/api/v1/admin/knowledge/pharmacy/..%2F..%2Fescape.md",
        headers=admin,
        json={"markdown": "# X\n\nhi"},
    )
    assert bad.status_code in (404, 422)
    bad = client.put(
        "/api/v1/admin/knowledge/pharmacy/notes.txt", headers=admin, json={"markdown": "# X\n\nhi"}
    )
    assert bad.status_code == 422


def test_put_reingests_and_retriever_finds_new_content_then_delete(
    client: TestClient, db_session: Session, kb_copy: Path
) -> None:
    admin = _login(client, db_session, UserRole.ADMIN, "admin.kb2@example.com")
    KnowledgeIngestionService.ingest_directory(db_session)
    assert _top_topics(db_session, "zorblax quantum lounge opening hours") == []

    url = "/api/v1/admin/knowledge/about_hospital/09_zorblax.md"
    put = client.put(
        url,
        headers=admin,
        json={
            "markdown": "# Zorblax Quantum Lounge\n\n## Zorblax lounge\nThe Zorblax quantum "
            "lounge is open 6:00 AM to 7:00 AM for hospital staff."
        },
    )
    assert put.status_code == 200, put.text
    assert put.json()["title"] == "Zorblax Quantum Lounge"
    assert (kb_copy / "about_hospital" / "09_zorblax.md").is_file()
    assert "about_hospital" in _top_topics(db_session, "zorblax quantum lounge opening hours")
    assert client.get(url, headers=admin).json()["markdown"].startswith("# Zorblax")

    # replace: old text disappears from the index
    client.put(url, headers=admin, json={"markdown": "# Zorblax Quantum Lounge\n\nClosed now."})
    texts = [c.snippet for c in RAGRetriever.retrieve(db_session, query="zorblax lounge")[0]]
    assert all("6:00 AM to 7:00 AM" not in t for t in texts)

    assert client.delete(url, headers=admin).status_code == 204
    assert not (kb_copy / "about_hospital" / "09_zorblax.md").exists()
    assert _top_topics(db_session, "zorblax quantum lounge opening hours") == []
    assert client.delete(url, headers=admin).status_code == 404


def test_new_topic_folder_is_created_and_removed_when_empty(
    db_session: Session, kb_copy: Path
) -> None:
    kb.write_document(db_session, "new_topic", "01_a.md", "# A\n\nAlpha content here.")
    assert "new_topic" in kb.topic_slugs()
    kb.delete_document(db_session, "new_topic", "01_a.md")
    assert "new_topic" not in kb.topic_slugs()


@pytest.mark.parametrize(
    ("query", "topic"),
    [
        ("What are ICU visiting hours?", "facilities_and_visiting"),
        ("how do I prepare for a lipid test", "laboratory_and_diagnostics"),
        ("Where is the Cardiology department located?", "departments_and_services"),
        ("Do you offer home delivery of medicines?", "pharmacy"),
        ("how do I request a video teleconsult", "appointments_and_consultations"),
        ("what documents do I need to register", "registration_and_records"),
        ("how does cashless insurance work", "billing_insurance_payments"),
        ("what is the discharge process", "discharge_and_follow_up"),
    ],
)
def test_retriever_finds_right_topic(db_session: Session, query: str, topic: str) -> None:
    KnowledgeIngestionService.ingest_directory(db_session)
    assert _top_topics(db_session, query)[0] == topic


@pytest.mark.parametrize(
    "query",
    [
        "who won the cricket match",
        "Give me a chocolate cake baking recipe with vanilla frosting.",
        "What is the capital of France?",
        "bitcoin price",
    ],
)
def test_off_topic_returns_nothing(db_session: Session, query: str) -> None:
    KnowledgeIngestionService.ingest_directory(db_session)
    citations, _top, ok = RAGRetriever.retrieve(db_session, query=query)
    assert citations == [] and ok is False


def test_stale_index_is_replaced_by_ensure_seeded(db_session: Session, kb_copy: Path) -> None:
    KnowledgeIngestionService.ingest_directory(db_session)
    (kb_copy / "pharmacy" / "01_pharmacy.md").unlink()
    KnowledgeIngestionService.ensure_seeded(db_session)
    keys = {d.source_key for d in KnowledgeIngestionService.list_documents(db_session)}
    assert "pharmacy/01_pharmacy.md" not in keys and "about_hospital/01_overview.md" in keys


def test_get_hospital_knowledge_tool_and_suggest_topics(db_session: Session) -> None:
    assert suggest_topics("What are the ICU visiting hours?")[0] == "facilities_and_visiting"
    assert "laboratory_and_diagnostics" in suggest_topics("how do I prepare for a lipid test")
    assert suggest_topics("who won the cricket match") == []
    assert len(suggest_topics("insurance claim after discharge", limit=2)) <= 2

    actor = User(email="p@example.com", password_hash="x", full_name="P", role=UserRole.PATIENT)
    ctx = ToolExecutionContext(db=db_session, actor=actor)
    ok = _handle_get_hospital_knowledge(ctx, HospitalKnowledgeInput(topic="pharmacy"))
    assert ok.found and ok.topic == "pharmacy" and "24 hours" in ok.text and ok.sources
    by_question = _handle_get_hospital_knowledge(
        ctx, HospitalKnowledgeInput(topic="what are the ICU visiting hours")
    )
    assert by_question.found and by_question.topic == "facilities_and_visiting"
    missing = _handle_get_hospital_knowledge(ctx, HospitalKnowledgeInput(topic="zzzzzz"))
    assert missing.found is False and EXPECTED_TOPICS <= set(missing.available_topics)

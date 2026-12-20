"""Run patient phrasing against the full mixed hospital corpus, including the room index."""

import pytest
from sqlalchemy import select

from app.core.exceptions import ExternalServiceError
from app.modules.rag.embeddings.deterministic import DeterministicEmbeddingProvider
from app.modules.rag.ingestion import KnowledgeIngestionService
from app.modules.rag.models import KnowledgeDocument
from app.modules.rag.retriever import RAGRetriever
from app.scripts import seed_directory

CASES = [
    ("what documents are needed for registration", "Documents needed for registration"),
    ("What ID should I bring to register", "Documents needed for registration"),
    ("Can I pay with UPI", "Payment methods"),
    ("When does the pharmacy close", "Location and hours"),
    ("What are ICU visiting hours", "Intensive Care Unit (ICU) visiting hours"),
    ("What time can I visit the NICU", "NICU visiting hours"),
    ("Is there a wheelchair at the entrance", "Wheelchairs and mobility help"),
    ("Who can see my medical records", "Who can see your information"),
    ("do you deliver medicines to my home", "Home delivery"),
    ("what do I bring for cashless insurance", "Cashless process for planned admissions"),
    ("what is the cancellation policy", "Rescheduling and cancelling"),
    ("What about a CT scan", "CT scan"),
    ("How do I prepare for MRI", "MRI scan and metal safety"),
    ("do you have WiFi", "Wi-Fi"),
    ("how do I book an appointment", "How to book an appointment"),
    ("When can I give a blood sample", "Sample collection hours"),
    ("how long will my lab report take", "Report turnaround"),
    ("when is sample collection open on Sunday", "Sample collection hours"),
    ("Is parking available", "Parking"),
    ("Where do I collect medicine", "hospital-rooms/A-011"),
    (
        "how do I download my prescription",
        "Downloading reports, prescriptions, invoices and appointment slips",
    ),
    ("Are video consultations offered", "What is a teleconsult"),
    ("Where is Dr. Rao", "hospital-rooms/A-204"),
    ("Can I pay using bitcoin", None),
    ("bitcoin price", None),
    ("Where is the moon base", None),
    ("What is my password", None),
    ("Where is the telecom department", None),
    ("Can my dog stay overnight", None),
    ("How do I file a complaint", "How to give feedback or complain"),
]


def test_top_result_or_abstention_for_full_corpus(db_session):
    seed_directory.seed(db_session)
    KnowledgeIngestionService.ensure_seeded(db_session)
    failures = []
    for question, expected in CASES:
        hits, _, sufficient = RAGRetriever.retrieve(db_session, query=question, top_k=1)
        actual = (hits[0].section_heading or hits[0].source_key) if hits else None
        if expected != actual or sufficient != bool(expected):
            failures.append((question, expected, actual))
    assert not failures


def test_lexical_fallback_and_withdrawn_document(db_session, monkeypatch):
    provider = DeterministicEmbeddingProvider()
    KnowledgeIngestionService.ensure_seeded(db_session, embedding_provider=provider)

    def offline(_text):
        raise ExternalServiceError("offline")

    monkeypatch.setattr(provider, "embed_query", offline)
    hits, _, ok = RAGRetriever.retrieve(
        db_session, query="Can I pay with UPI?", embedding_provider=provider
    )
    assert ok and hits[0].section_heading == "Payment methods"
    document = db_session.get(KnowledgeDocument, hits[0].document_id)
    document.is_approved_source = False
    key = document.source_key
    db_session.commit()
    KnowledgeIngestionService.ingest_directory(db_session, force=True, embedding_provider=provider)
    refreshed = db_session.scalar(
        select(KnowledgeDocument).where(KnowledgeDocument.source_key == key)
    )
    assert refreshed and not refreshed.is_approved_source
    hits, _, _ = RAGRetriever.retrieve(
        db_session, query="Can I pay with UPI?", embedding_provider=provider
    )
    assert not any(c.source_key == key for c in hits)


def test_failed_replacement_preserves_approved_index(db_session, monkeypatch):
    provider = DeterministicEmbeddingProvider()
    KnowledgeIngestionService.ensure_seeded(db_session, embedding_provider=provider)
    monkeypatch.setattr(provider, "embed_documents", lambda _: [])
    with pytest.raises(ExternalServiceError):
        KnowledgeIngestionService.ingest_directory(
            db_session, force=True, embedding_provider=provider
        )
    assert KnowledgeIngestionService.ensure_seeded(db_session) is None

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, require_roles
from app.core.rate_limit import require_ai_rate_limit
from app.db.session import get_db
from app.modules.auth.models import User, UserRole
from app.modules.navigation.service import list_rooms, match_rooms, room_reference
from app.modules.rag import topics as kb_topics
from app.modules.rag.ingestion import KnowledgeIngestionService
from app.modules.rag.retriever import RAGRetriever
from app.modules.rag.schemas import (
    IngestReportResponse,
    KnowledgeDocumentContent,
    KnowledgeDocumentRead,
    KnowledgeDocumentWrite,
    KnowledgeTopicInfo,
    RAGQueryRequest,
    RAGQueryResponse,
)

logger = logging.getLogger(__name__)

try:  # the audit module belongs to the admin workstream; knowledge admin works without it
    from app.modules.admin.audit import record_audit
except ImportError:  # pragma: no cover
    record_audit = None

knowledge_router = APIRouter(prefix="/knowledge", tags=["Hospital Knowledge Base (RAG)"])
admin_router = APIRouter(prefix="/admin/knowledge", tags=["Knowledge Admin"])
# main.py mounts `router`; it carries both the public /knowledge and the admin routes.
router = APIRouter()


@knowledge_router.get(
    "/documents",
    response_model=list[KnowledgeDocumentRead],
    summary="List indexed synthetic hospital knowledge base documents",
)
def list_knowledge_documents(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[KnowledgeDocumentRead]:
    KnowledgeIngestionService.ensure_seeded(db)
    docs = KnowledgeIngestionService.list_documents(db)
    return [KnowledgeDocumentRead.model_validate(d) for d in docs]


@knowledge_router.post(
    "/ingest",
    response_model=IngestReportResponse,
    summary="Run document ingestion pipeline into PostgreSQL pgvector (Admin only)",
)
def ingest_knowledge_base(
    _admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
    db: Annotated[Session, Depends(get_db)],
    force: bool = Query(default=False),
) -> IngestReportResponse:
    return KnowledgeIngestionService.ingest_directory(db, force=force)


@knowledge_router.post(
    "/query",
    response_model=RAGQueryResponse,
    summary="Query the hospital knowledge base using pgvector similarity search",
)
def query_knowledge_base(
    payload: RAGQueryRequest,
    _user: Annotated[User, Depends(require_ai_rate_limit)],
    db: Annotated[Session, Depends(get_db)],
) -> RAGQueryResponse:
    KnowledgeIngestionService.ensure_seeded(db)
    citations, top_sim, sufficient = RAGRetriever.retrieve(
        db,
        query=payload.query,
        top_k=payload.top_k,
        min_similarity=payload.min_similarity,
    )
    matches = match_rooms(payload.query, list_rooms(db)) if room_reference(payload.query) else []
    if len(matches) > 1:
        choices = " or ".join(f"{room.code} ({room.name})" for room in matches)
        answer = f"That room number appears in more than one block. Did you mean {choices}?"
    elif not sufficient:
        answer = (
            "I do not have sufficient hospital policy information in the knowledge base to answer "
            "that reliably. Please contact our hospital reception or clinical staff for assistance."
        )
    else:
        source_names = ", ".join(dict.fromkeys(c.title for c in citations))
        answer = f"{citations[0].snippet}\n\nSources: {source_names}"

    return RAGQueryResponse(
        query=payload.query,
        normalized_english_query=payload.query,
        sufficient_evidence=sufficient,
        top_similarity=top_sim,
        answer=answer,
        citations=citations,
    )


def _audit(db: Session, admin: User, action: str, topic: str, filename: str, summary: str) -> None:
    """Best-effort audit row; never blocks a knowledge edit (e.g. table not migrated yet)."""
    if record_audit is None:
        return
    try:
        with db.begin_nested():
            record_audit(db, admin, action, "knowledge_document", f"{topic}/{filename}", summary)
        db.commit()
    except Exception:  # noqa: BLE001
        logger.warning("knowledge audit write skipped", exc_info=True)


AdminUser = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
DbSession = Annotated[Session, Depends(get_db)]


@admin_router.get("/topics", response_model=list[KnowledgeTopicInfo], summary="List topics")
def admin_list_topics(_admin: AdminUser) -> list[KnowledgeTopicInfo]:
    return kb_topics.list_topics()


@admin_router.get(
    "/{topic}/{filename}",
    response_model=KnowledgeDocumentContent,
    summary="Read one knowledge document (Markdown)",
)
def admin_get_document(topic: str, filename: str, _admin: AdminUser) -> KnowledgeDocumentContent:
    return kb_topics.read_document(topic, filename)


@admin_router.put(
    "/{topic}/{filename}",
    response_model=KnowledgeDocumentContent,
    summary="Create or replace a knowledge document and re-index it",
)
def admin_put_document(
    topic: str,
    filename: str,
    payload: KnowledgeDocumentWrite,
    admin: AdminUser,
    db: DbSession,
) -> KnowledgeDocumentContent:
    doc = kb_topics.write_document(db, topic, filename, payload.markdown)
    _audit(db, admin, "knowledge.update", topic, filename, f"Saved {topic}/{filename}")
    return doc


@admin_router.delete(
    "/{topic}/{filename}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a knowledge document and its index entries",
)
def admin_delete_document(topic: str, filename: str, admin: AdminUser, db: DbSession) -> Response:
    kb_topics.delete_document(db, topic, filename)
    _audit(db, admin, "knowledge.delete", topic, filename, f"Deleted {topic}/{filename}")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# Included last: include_router copies the routes registered so far.
router.include_router(knowledge_router)
router.include_router(admin_router)

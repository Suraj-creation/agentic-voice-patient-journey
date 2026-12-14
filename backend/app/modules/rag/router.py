from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, require_roles
from app.core.rate_limit import require_ai_rate_limit
from app.db.session import get_db
from app.modules.auth.models import User, UserRole
from app.modules.rag.ingestion import KnowledgeIngestionService
from app.modules.rag.retriever import RAGRetriever
from app.modules.rag.schemas import (
    IngestReportResponse,
    KnowledgeDocumentRead,
    RAGQueryRequest,
    RAGQueryResponse,
)

router = APIRouter(prefix="/knowledge", tags=["Hospital Knowledge Base (RAG)"])


@router.get(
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


@router.post(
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


@router.post(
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
    if not sufficient:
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

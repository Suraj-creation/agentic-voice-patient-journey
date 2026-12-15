from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class KnowledgeDocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_key: str
    title: str
    category: str
    language: str
    source_path: str
    content_hash: str
    is_approved_source: bool
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class SourceCitation(BaseModel):
    document_id: UUID
    source_key: str
    title: str
    category: str
    section_heading: str | None = None
    chunk_index: int
    similarity_score: float = Field(ge=-1.0, le=1.0)
    snippet: str


class RAGQueryRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    language: str | None = Field(default=None, min_length=2, max_length=10)
    top_k: int | None = Field(default=None, ge=1, le=10)
    min_similarity: float | None = Field(default=None, ge=0.0, le=1.0)


class RAGQueryResponse(BaseModel):
    query: str
    normalized_english_query: str
    sufficient_evidence: bool
    top_similarity: float
    answer: str
    citations: list[SourceCitation]


class IngestReportResponse(BaseModel):
    documents_scanned: int
    documents_ingested: int
    documents_skipped: int
    chunks_created: int


class KnowledgeDocInfo(BaseModel):
    filename: str
    title: str
    updated_at: datetime
    chars: int


class KnowledgeTopicInfo(BaseModel):
    topic: str
    title: str
    documents: list[KnowledgeDocInfo]


class KnowledgeTopicText(BaseModel):
    """A whole topic concatenated for grounding, with the titles of the files it came from."""

    topic: str
    title: str
    text: str
    sources: list[str]


class KnowledgeDocumentContent(KnowledgeDocInfo):
    topic: str
    markdown: str


class KnowledgeDocumentWrite(BaseModel):
    markdown: str = Field(min_length=1, max_length=200_000)

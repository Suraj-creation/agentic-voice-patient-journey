from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.rag.chunker import chunk_document_text
from app.modules.rag.embeddings.base import EmbeddingProvider
from app.modules.rag.embeddings.factory import get_embedding_provider
from app.modules.rag.extractor import SUPPORTED_EXTENSIONS, extract_text_from_file
from app.modules.rag.models import KnowledgeChunk, KnowledgeDocument
from app.modules.rag.schemas import IngestReportResponse


def resolve_knowledge_base_dir(custom_dir: Path | str | None = None) -> Path:
    """Resolve knowledge base directory relative to backend root when needed."""
    settings = get_settings()
    target = Path(custom_dir or settings.KNOWLEDGE_BASE_DIR)
    if target.is_absolute():
        return target
    backend_root = Path(__file__).resolve().parents[3]
    return backend_root / target


class KnowledgeIngestionService:
    """Document ingestion pipeline: extract -> chunk -> embed -> persist to pgvector."""

    @staticmethod
    def ingest_directory(
        db: Session,
        *,
        directory: Path | str | None = None,
        embedding_provider: EmbeddingProvider | None = None,
        force: bool = False,
    ) -> IngestReportResponse:
        root_dir = resolve_knowledge_base_dir(directory)
        provider = embedding_provider or get_embedding_provider()

        if not root_dir.exists():
            return IngestReportResponse(
                documents_scanned=0,
                documents_ingested=0,
                documents_skipped=0,
                chunks_created=0,
            )

        files = sorted(
            p
            for p in root_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
        )

        scanned = len(files)
        ingested = 0
        skipped = 0
        chunks_created = 0

        for file_path in files:
            extracted = extract_text_from_file(file_path, root_dir=root_dir)
            existing = db.scalar(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.source_key == extracted.source_key
                )
            )
            if (
                existing is not None
                and existing.content_hash == extracted.content_hash
                and not force
            ):
                skipped += 1
                continue

            if existing is not None:
                db.delete(existing)
                db.flush()

            text_chunks = chunk_document_text(
                title=extracted.title,
                content=extracted.content,
            )
            if not text_chunks:
                skipped += 1
                continue

            vectors = provider.embed_documents([c.content for c in text_chunks])

            doc = KnowledgeDocument(
                source_key=extracted.source_key,
                title=extracted.title,
                category=extracted.category,
                language=extracted.language,
                source_path=extracted.source_path,
                content_hash=extracted.content_hash,
                is_approved_source=True,
                metadata_json={"chunk_count": len(text_chunks)},
            )
            db.add(doc)
            db.flush()

            for chunk_obj, vec in zip(text_chunks, vectors, strict=True):
                db.add(
                    KnowledgeChunk(
                        document_id=doc.id,
                        chunk_index=chunk_obj.chunk_index,
                        section_heading=chunk_obj.section_heading,
                        content=chunk_obj.content,
                        token_count=chunk_obj.token_count,
                        embedding=vec,
                        metadata_json={
                            "source_key": extracted.source_key,
                            "title": extracted.title,
                            "category": extracted.category,
                            "section_heading": chunk_obj.section_heading,
                        },
                    )
                )
            chunks_created += len(text_chunks)
            ingested += 1

        db.commit()
        return IngestReportResponse(
            documents_scanned=scanned,
            documents_ingested=ingested,
            documents_skipped=skipped,
            chunks_created=chunks_created,
        )

    @staticmethod
    def ensure_seeded(
        db: Session,
        *,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> IngestReportResponse | None:
        doc_count = db.scalar(select(func.count(KnowledgeDocument.id))) or 0
        if doc_count > 0:
            return None
        return KnowledgeIngestionService.ingest_directory(
            db, embedding_provider=embedding_provider, force=False
        )

    @staticmethod
    def list_documents(db: Session) -> list[KnowledgeDocument]:
        return list(
            db.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.source_key.asc())).all()
        )

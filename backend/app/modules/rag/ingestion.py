import hashlib
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.modules.departments.models import Department
from app.modules.navigation.service import (
    ROOM_SOURCE_PREFIX,
    doctors_by_room,
    list_rooms,
    room_document_text,
)
from app.modules.rag.chunker import chunk_document_text
from app.modules.rag.embeddings.base import EmbeddingProvider
from app.modules.rag.embeddings.factory import get_embedding_provider
from app.modules.rag.extractor import (
    SUPPORTED_EXTENSIONS,
    ExtractedDocument,
    extract_text_from_file,
)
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


def _kb_files(root_dir: Path) -> list[Path]:
    return sorted(
        p for p in root_dir.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )


def _room_documents(db: Session) -> list[ExtractedDocument]:
    rooms = list_rooms(db)
    if not rooms:
        return []
    doctors = doctors_by_room(db, rooms)
    departments = {dept.id: dept for dept in db.scalars(select(Department))}
    documents = []
    for room in rooms:
        content = room_document_text(
            room, departments.get(room.department_id), doctors.get(room.code, [])
        )
        documents.append(
            ExtractedDocument(
                source_key=f"{ROOM_SOURCE_PREFIX}{room.code}",
                title=f"{room.name} · Room {room.code}",
                category="departments_and_services",
                language="en",
                source_path=f"hospital_rooms/{room.code}",
                content=content,
                content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            )
        )
    return documents


class KnowledgeIngestionService:
    """Document ingestion pipeline: extract -> chunk -> embed -> persist to pgvector."""

    @staticmethod
    def ingest_file(
        db: Session,
        file_path: Path,
        *,
        root_dir: Path,
        provider: EmbeddingProvider,
        force: bool = False,
    ) -> int | None:
        """Ingest one file (no commit). Returns chunks created, or None when skipped."""
        return KnowledgeIngestionService.ingest_document(
            db,
            extract_text_from_file(file_path, root_dir=root_dir),
            provider=provider,
            force=force,
        )

    @staticmethod
    def ingest_document(
        db: Session,
        extracted: ExtractedDocument,
        *,
        provider: EmbeddingProvider,
        force: bool = False,
    ) -> int | None:
        existing = db.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.source_key == extracted.source_key)
        )
        if existing is not None and existing.content_hash == extracted.content_hash and not force:
            return None

        text_chunks = chunk_document_text(title=extracted.title, content=extracted.content)
        if not text_chunks:
            return None

        vectors = provider.embed_documents([c.content for c in text_chunks])
        if len(vectors) != len(text_chunks) or any(len(v) != provider.dimension for v in vectors):
            raise ExternalServiceError("Embedding service returned an incomplete document.")

        approved = existing is None or existing.is_approved_source
        if existing is not None:
            db.delete(existing)
            db.flush()

        doc = KnowledgeDocument(
            source_key=extracted.source_key,
            title=extracted.title,
            category=extracted.category,
            language=extracted.language,
            source_path=extracted.source_path,
            content_hash=extracted.content_hash,
            is_approved_source=approved,
            metadata_json={"chunk_count": len(text_chunks), "topic": extracted.category},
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
                        "topic": extracted.category,
                        "section_heading": chunk_obj.section_heading,
                    },
                )
            )
        return len(text_chunks)

    @staticmethod
    def remove_source(db: Session, source_key: str) -> bool:
        """Delete one indexed document (no commit). Returns True if it existed."""
        existing = db.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.source_key == source_key)
        )
        if existing is None:
            return False
        db.delete(existing)
        db.flush()
        return True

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

        files = _kb_files(root_dir)
        room_docs = _room_documents(db)
        scanned = len(files) + len(room_docs)
        ingested = 0
        skipped = 0
        chunks_created = 0

        for file_path in files:
            created = KnowledgeIngestionService.ingest_file(
                db, file_path, root_dir=root_dir, provider=provider, force=force
            )
            if created is None:
                skipped += 1
            else:
                chunks_created += created
                ingested += 1
        for document in room_docs:
            created = KnowledgeIngestionService.ingest_document(
                db, document, provider=provider, force=force
            )
            if created is None:
                skipped += 1
            else:
                chunks_created += created
                ingested += 1

        # Drop indexed documents whose source file or room no longer exists.
        on_disk = {p.relative_to(root_dir).as_posix() for p in files}
        on_disk.update(doc.source_key for doc in room_docs)
        for doc in db.scalars(select(KnowledgeDocument)).all():
            managed = root_dir.exists() or doc.source_key.startswith(ROOM_SOURCE_PREFIX)
            if managed and doc.source_key not in on_disk:
                db.delete(doc)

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
        """Ingest when the index is empty or differs from the folder on disk (files or content)."""
        indexed = dict(
            db.execute(select(KnowledgeDocument.source_key, KnowledgeDocument.content_hash)).all()
        )
        if indexed:
            root_dir = resolve_knowledge_base_dir()
            # Compare content hashes too, so editing an existing file is re-indexed.
            on_disk = (
                {
                    p.relative_to(root_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in _kb_files(root_dir)
                }
                if root_dir.exists()
                else {
                    key: value
                    for key, value in indexed.items()
                    if not key.startswith(ROOM_SOURCE_PREFIX)
                }
            )
            on_disk.update({doc.source_key: doc.content_hash for doc in _room_documents(db)})
            if indexed == on_disk:
                return None
        return KnowledgeIngestionService.ingest_directory(
            db, embedding_provider=embedding_provider, force=False
        )

    @staticmethod
    def list_documents(db: Session) -> list[KnowledgeDocument]:
        return list(
            db.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.source_key.asc())).all()
        )

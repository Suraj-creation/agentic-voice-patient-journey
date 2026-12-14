import math

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.rag.embeddings.base import EmbeddingProvider
from app.modules.rag.embeddings.factory import get_embedding_provider
from app.modules.rag.models import KnowledgeChunk, KnowledgeDocument
from app.modules.rag.schemas import SourceCitation


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


class RAGRetriever:
    """Similarity search retriever backed by PostgreSQL pgvector (with SQLite test fallback)."""

    @staticmethod
    def retrieve(
        db: Session,
        *,
        query: str,
        embedding_provider: EmbeddingProvider | None = None,
        top_k: int | None = None,
        min_similarity: float | None = None,
    ) -> tuple[list[SourceCitation], float, bool]:
        settings = get_settings()
        provider = embedding_provider or get_embedding_provider()
        k = top_k or settings.RAG_TOP_K
        threshold = (
            min_similarity if min_similarity is not None else settings.RAG_MIN_SIMILARITY_SCORE
        )

        clean_query = query.strip()
        if not clean_query:
            return [], 0.0, False

        query_vec = provider.embed_query(clean_query)
        dialect_name = db.bind.dialect.name if db.bind is not None else "sqlite"

        scored: list[tuple[KnowledgeChunk, KnowledgeDocument, float]] = []
        has_pgvector = False
        if dialect_name == "postgresql":
            has_pgvector = bool(
                db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).scalar()
            )
        if dialect_name == "postgresql" and has_pgvector:
            dist_col = KnowledgeChunk.embedding.cosine_distance(query_vec).label("cosine_dist")
            rows = db.execute(
                select(KnowledgeChunk, KnowledgeDocument, dist_col)
                .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
                .where(KnowledgeDocument.is_approved_source.is_(True))
                .order_by(dist_col.asc())
                .limit(k)
            ).all()
            for chunk, doc, distance in rows:
                sim = max(-1.0, min(1.0, 1.0 - float(distance)))
                scored.append((chunk, doc, sim))
        else:
            rows = db.execute(
                select(KnowledgeChunk, KnowledgeDocument)
                .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
                .where(KnowledgeDocument.is_approved_source.is_(True))
            ).all()
            all_scored = [
                (chunk, doc, _cosine_similarity(query_vec, list(chunk.embedding)))
                for chunk, doc in rows
            ]
            all_scored.sort(key=lambda item: item[2], reverse=True)
            scored = all_scored[:k]

        if not scored:
            return [], 0.0, False

        top_similarity = round(max(sim for _, _, sim in scored), 4)
        citations: list[SourceCitation] = []
        for chunk, doc, sim in scored:
            if sim < threshold:
                continue
            citations.append(
                SourceCitation(
                    document_id=doc.id,
                    source_key=doc.source_key,
                    title=doc.title,
                    category=doc.category,
                    section_heading=chunk.section_heading,
                    chunk_index=chunk.chunk_index,
                    similarity_score=round(sim, 4),
                    snippet=chunk.content,
                )
            )

        return citations, top_similarity, len(citations) > 0

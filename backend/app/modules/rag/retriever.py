import math

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.rag.embeddings.base import EmbeddingProvider
from app.modules.rag.embeddings.factory import get_embedding_provider
from app.modules.rag.lexical import lexical_scores
from app.modules.rag.models import KnowledgeChunk, KnowledgeDocument
from app.modules.rag.schemas import SourceCitation

# Final score = EMBEDDING_WEIGHT * cosine + (1 - EMBEDDING_WEIGHT) * lexical (BM25-style) coverage.
EMBEDDING_WEIGHT = 0.3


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
    """Hybrid retriever: embedding cosine (pgvector, SQLite fallback) blended with BM25 keywords."""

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

        has_pgvector = False
        if dialect_name == "postgresql":
            has_pgvector = bool(
                db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).scalar()
            )
        # The knowledge base is small (hundreds of chunks), so every approved chunk is scored.
        if dialect_name == "postgresql" and has_pgvector:
            dist_col = KnowledgeChunk.embedding.cosine_distance(query_vec).label("cosine_dist")
            rows = db.execute(
                select(KnowledgeChunk, KnowledgeDocument, dist_col)
                .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
                .where(KnowledgeDocument.is_approved_source.is_(True))
            ).all()
            embedded = [(c, d, 1.0 - float(dist)) for c, d, dist in rows]
        else:
            rows = db.execute(
                select(KnowledgeChunk, KnowledgeDocument)
                .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
                .where(KnowledgeDocument.is_approved_source.is_(True))
            ).all()
            embedded = [(c, d, _cosine_similarity(query_vec, list(c.embedding))) for c, d in rows]

        if not embedded:
            return [], 0.0, False

        lexical = lexical_scores(clean_query, [c.content for c, _, _ in embedded])
        scored = [
            (chunk, doc, EMBEDDING_WEIGHT * max(0.0, min(1.0, emb)) + (1 - EMBEDDING_WEIGHT) * lex)
            for (chunk, doc, emb), lex in zip(embedded, lexical, strict=True)
        ]
        scored.sort(key=lambda item: item[2], reverse=True)
        scored = scored[:k]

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

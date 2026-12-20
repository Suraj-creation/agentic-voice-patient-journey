import logging
import math
import re

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.modules.navigation.service import (
    LOCATION_CUE,
    ROOM_SOURCE_PREFIX,
    list_rooms,
    match_rooms,
    room_reference,
)
from app.modules.rag.embeddings.base import EmbeddingProvider
from app.modules.rag.embeddings.factory import get_embedding_provider
from app.modules.rag.lexical import lexical_scores, section_hint, tokenize
from app.modules.rag.models import KnowledgeChunk, KnowledgeDocument
from app.modules.rag.schemas import SourceCitation

# Final score = EMBEDDING_WEIGHT * cosine + (1 - EMBEDDING_WEIGHT) * lexical (BM25-style) coverage.
EMBEDDING_WEIGHT = 0.3
logger = logging.getLogger(__name__)


def _rank(query_terms: set[str], chunk: KnowledgeChunk, cosine: float, lexical: float) -> float:
    """Prefer direct section matches over incidental mentions in a long document."""
    score = EMBEDDING_WEIGHT * max(0.0, min(1.0, cosine)) + (1 - EMBEDDING_WEIGHT) * lexical
    if not query_terms or not chunk.section_heading:
        return score
    heading = set(tokenize(chunk.section_heading))
    overlap = len(query_terms & heading) / len(query_terms)
    if overlap == 1 and len(query_terms) >= 2:
        return 0.65 + 0.35 * score
    # A generic term like "price" alone is weak evidence for a two-word question.
    if len(query_terms) == 2 and len(query_terms & set(tokenize(chunk.content))) < 2:
        return score * 0.5
    return 0.75 * score + 0.25 * overlap if overlap else score * 0.9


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
        if not clean_query or (
            re.search(r"\b(?:passwords?|passcodes?|otp|one.time codes?)\b", clean_query, re.I)
            and not re.search(r"\bwi[ -]?fi\b", clean_query, re.I)
        ):
            return [], 0.0, False

        explicit_room = room_reference(clean_query) is not None
        room_keys: set[str] = set()
        if explicit_room or LOCATION_CUE.search(clean_query):
            room_keys = {
                ROOM_SOURCE_PREFIX + room.code for room in match_rooms(clean_query, list_rooms(db))
            }
        if explicit_room and not room_keys:
            return [], 0.0, False

        approved = KnowledgeDocument.is_approved_source.is_(True)
        if room_keys:
            approved = approved & KnowledgeDocument.source_key.in_(room_keys)
        elif not LOCATION_CUE.search(clean_query):
            # A room's purpose alone cannot establish opening hours or hospital policy.
            approved = approved & ~KnowledgeDocument.source_key.startswith(ROOM_SOURCE_PREFIX)

        query_vec = []
        if not room_keys:
            try:
                query_vec = provider.embed_query(clean_query)
            except ExternalServiceError:
                logger.warning("Query embedding unavailable, using approved lexical results")
        dialect_name = db.bind.dialect.name if db.bind is not None else "sqlite"

        has_pgvector = False
        if query_vec and dialect_name == "postgresql":
            has_pgvector = bool(
                db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).scalar()
            )
        # The knowledge base is small (hundreds of chunks), so every approved chunk is scored.
        if dialect_name == "postgresql" and has_pgvector:
            dist_col = KnowledgeChunk.embedding.cosine_distance(query_vec).label("cosine_dist")
            rows = db.execute(
                select(KnowledgeChunk, KnowledgeDocument, dist_col)
                .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
                .where(approved)
            ).all()
            embedded = [(c, d, 1.0 - float(dist)) for c, d, dist in rows]
        else:
            rows = db.execute(
                select(KnowledgeChunk, KnowledgeDocument)
                .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
                .where(approved)
            ).all()
            embedded = [
                (c, d, _cosine_similarity(query_vec, list(c.embedding)) if query_vec else 0.0)
                for c, d in rows
            ]

        if not embedded:
            return [], 0.0, False

        hint = section_hint(clean_query)
        search_query = hint or clean_query
        query_terms = set(tokenize(search_query))
        lexical = lexical_scores(search_query, [c.content for c, _, _ in embedded])
        scored = [
            (
                chunk,
                doc,
                1.0 if doc.source_key in room_keys else _rank(query_terms, chunk, emb, lex),
            )
            for (chunk, doc, emb), lex in zip(embedded, lexical, strict=True)
        ]
        if not scored:
            return [], 0.0, False
        scored.sort(key=lambda item: (-item[2], item[1].source_key, item[0].chunk_index))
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

from app.core.config import get_settings
from app.modules.rag.embeddings.base import EmbeddingProvider
from app.modules.rag.embeddings.deterministic import DeterministicEmbeddingProvider
from app.modules.rag.embeddings.gemini import GeminiEmbeddingProvider


def get_embedding_provider() -> EmbeddingProvider:
    """Resolve the active embedding provider from server configuration."""
    settings = get_settings()
    if settings.EMBEDDING_PROVIDER == "gemini":
        return GeminiEmbeddingProvider(
            api_key=settings.GEMINI_API_KEY,
            model_name=settings.GEMINI_EMBEDDING_MODEL,
            dimension=settings.EMBEDDING_DIMENSION,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS,
        )
    return DeterministicEmbeddingProvider(dimension=settings.EMBEDDING_DIMENSION)

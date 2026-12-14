from abc import ABC, abstractmethod


class EmbeddingProvider(ABC):
    """Abstract embedding provider so vector generation can swap independently of RAG."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        """Vector dimensionality produced by this embedding provider."""

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Generate embedding vectors for a batch of document chunks."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        """Generate an embedding vector for a search query."""

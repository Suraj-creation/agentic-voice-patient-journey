import logging
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError

from google import genai
from google.genai import types

from app.core.exceptions import ExternalServiceError
from app.modules.rag.embeddings.base import EmbeddingProvider

logger = logging.getLogger(__name__)


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Gemini embedding model provider using configured vector dimensionality."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        dimension: int = 768,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model_name = model_name
        self._dimension = dimension
        self._timeout_seconds = timeout_seconds

    @property
    def dimension(self) -> int:
        return self._dimension

    def _embed_with_timeout(self, contents: list[str] | str, task_type: str) -> list[list[float]]:
        config = types.EmbedContentConfig(
            output_dimensionality=self._dimension,
            task_type=task_type,
        )
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(
                self._client.models.embed_content,
                model=self._model_name,
                contents=contents,
                config=config,
            )
            try:
                response = future.result(timeout=self._timeout_seconds)
            except FuturesTimeoutError as exc:
                raise ExternalServiceError(
                    "Gemini embedding request timed out; please retry."
                ) from exc
            except Exception as exc:
                logger.warning("Gemini embedding invocation failed: %s", type(exc).__name__)
                raise ExternalServiceError(
                    "Embedding service is temporarily unavailable."
                ) from exc

        embeddings = response.embeddings or []
        return [list(item.values or []) for item in embeddings]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return self._embed_with_timeout(texts, "RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> list[float]:
        vectors = self._embed_with_timeout([text], "RETRIEVAL_QUERY")
        if not vectors or not vectors[0]:
            raise ExternalServiceError("Embedding provider returned an empty vector.")
        return vectors[0]

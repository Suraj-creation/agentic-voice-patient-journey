import hashlib
import math
import re

from app.modules.rag.embeddings.base import EmbeddingProvider

_STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "if",
        "in",
        "is",
        "it",
        "may",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "please",
        "tell",
        "the",
        "their",
        "there",
        "this",
        "to",
        "up",
        "us",
        "was",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "you",
        "your",
    }
)

_CANONICAL_ALIASES: dict[str, str] = {
    "wi-fi": "wifi",
    "hours": "hour",
    "timing": "hour",
    "timings": "hour",
    "visiting": "visit",
    "visitors": "visit",
    "visitor": "visit",
    "appointments": "appointment",
    "booking": "book",
    "booked": "book",
    "rescheduling": "reschedule",
    "cancellation": "cancel",
    "cancelled": "cancel",
    "procedures": "procedure",
    "policies": "policy",
    "documents": "document",
    "locations": "location",
    "floors": "floor",
    "located": "location",
    "departments": "department",
    "cardiologists": "cardiology",
    "cardiologist": "cardiology",
    "dermatologists": "dermatology",
    "medications": "medication",
    "medicine": "medication",
    "follow-up": "followup",
    "follow-ups": "followup",
    "followups": "followup",
    "reminders": "reminder",
    "co-pays": "copay",
    "co-pay": "copay",
    "copays": "copay",
    "bills": "billing",
    "bill": "billing",
    "fees": "billing",
    "fee": "billing",
}


class DeterministicEmbeddingProvider(EmbeddingProvider):
    """Offline 768-dim signed-projection embedding provider for dev and automated tests."""

    def __init__(self, *, dimension: int = 768) -> None:
        self._dimension = dimension

    @property
    def dimension(self) -> int:
        return self._dimension

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        raw = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", text.lower())
        tokens: list[str] = []
        for tok in raw:
            norm = _CANONICAL_ALIASES.get(tok, tok)
            if norm in _STOP_WORDS or len(norm) < 2:
                continue
            tokens.append(norm)
        return tokens

    def _project_feature(self, vec: list[float], feature: str, weight: float) -> None:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=16).digest()
        idx1 = int.from_bytes(digest[0:4], "big") % self._dimension
        idx2 = int.from_bytes(digest[4:8], "big") % self._dimension
        sign1 = 1.0 if (digest[8] & 1) == 0 else -1.0
        sign2 = 1.0 if (digest[9] & 1) == 0 else -1.0
        vec[idx1] += sign1 * weight
        vec[idx2] += sign2 * (weight * 0.7)

    def _embed_single(self, text: str) -> list[float]:
        vec = [0.0] * self._dimension
        tokens = self._tokenize(text)
        if not tokens:
            return vec

        for tok in tokens:
            self._project_feature(vec, f"w:{tok}", 2.5)
            if len(tok) >= 5:
                # Subword 4-grams help mild morphological overlap
                for i in range(len(tok) - 3):
                    self._project_feature(vec, f"g:{tok[i : i + 4]}", 0.35)

        for i in range(len(tokens) - 1):
            self._project_feature(vec, f"b:{tokens[i]}_{tokens[i + 1]}", 1.2)

        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            return vec
        return [round(v / norm, 7) for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_single(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed_single(text)

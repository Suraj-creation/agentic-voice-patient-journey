import threading
import time
from collections import defaultdict, deque
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import get_settings
from app.core.dependencies import get_current_user
from app.core.exceptions import RateLimitExceededError
from app.modules.auth.models import User


class SlidingWindowRateLimiter:
    """Thread-safe in-process sliding-window rate limiter for AI endpoints."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, *, key: str, max_requests: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                raise RateLimitExceededError(
                    "Too many AI requests; please wait before retrying.",
                    extra={"retry_after_seconds": retry_after},
                )
            bucket.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


ai_rate_limiter = SlidingWindowRateLimiter()


def require_ai_rate_limit(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Enforce per-user rate limiting on AI assistant & RAG query endpoints."""
    app_settings = getattr(request.app.state, "settings", None) or get_settings()
    ai_rate_limiter.check(
        key=f"ai:{current_user.id}",
        max_requests=app_settings.AI_RATE_LIMIT_REQUESTS,
        window_seconds=app_settings.AI_RATE_LIMIT_WINDOW_SECONDS,
    )
    return current_user

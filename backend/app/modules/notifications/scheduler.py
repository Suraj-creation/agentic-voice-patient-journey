import asyncio
import contextlib
import logging

from app.db.session import SessionLocal
from app.modules.notifications.service import NotificationService

logger = logging.getLogger(__name__)


async def notification_poll_loop(*, interval_seconds: int = 30) -> None:
    """Lightweight in-process polling loop replacing Redis/Celery for prototype demo delivery."""
    while True:
        try:
            with SessionLocal() as db:
                dispatched = NotificationService.dispatch_due_notifications(db)
                if dispatched:
                    logger.info("Dispatched %d due notifications", len(dispatched))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Notification poll tick skipped: %s", type(exc).__name__)

        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.sleep(interval_seconds)

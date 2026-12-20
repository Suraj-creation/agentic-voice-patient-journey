import asyncio
import logging

from app.db.base import utc_now
from app.db.session import SessionLocal
from app.modules.care.service import CareService
from app.modules.notifications.service import NotificationService

logger = logging.getLogger(__name__)


def run_scheduled_maintenance() -> None:
    with SessionLocal() as db:
        dispatched = NotificationService.dispatch_due_notifications(db)
        if dispatched:
            logger.info("Dispatched %d due notifications", len(dispatched))
        escalated = CareService.escalate_overdue(db, utc_now())
        if escalated:
            logger.info("Escalated %d overdue care tasks", len(escalated))


async def notification_poll_loop(*, interval_seconds: int = 30) -> None:
    """Lightweight in-process polling loop replacing Redis/Celery for prototype demo delivery."""
    while True:
        try:
            # Blocking DB work runs off the event loop so requests are never stalled by a tick.
            await asyncio.to_thread(run_scheduled_maintenance)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Notification poll tick skipped: %s", type(exc).__name__)
        # Cancellation must propagate here, or shutdown/reload waits on this task forever.
        await asyncio.sleep(interval_seconds)

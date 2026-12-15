from typing import Any

from sqlalchemy.orm import Session

from app.modules.admin.models import AuditEvent


def record_audit(
    db: Session,
    actor: Any,
    action: str,
    entity: str,
    entity_id: Any,
    summary: str,
) -> AuditEvent:
    """Add an audit row to the session. The caller commits (same transaction as the change).

    `actor` is a User (or None for system actions); `entity_id` is stringified.
    """
    event = AuditEvent(
        actor_user_id=getattr(actor, "id", None),
        action=action,
        entity=entity,
        entity_id=None if entity_id is None else str(entity_id),
        summary=summary[:2000],
    )
    db.add(event)
    return event

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import STAFF_ROLES
from app.core.exceptions import ForbiddenError, NotFoundError
from app.db.base import utc_now
from app.modules.auth.models import User, UserRole
from app.modules.followups.models import FollowUp
from app.modules.notifications.models import DeliveryStatus, Notification, NotificationType
from app.modules.notifications.schemas import NotificationCreate, NotificationStatusUpdate
from app.modules.patients.models import Patient
from app.modules.patients.service import PatientService


class NotificationService:
    """Domain service for scheduling, in-app reading, and simulated notification delivery."""

    @staticmethod
    def emit_for_patient(
        db: Session,
        *,
        patient_id: UUID,
        notification_type: NotificationType,
        message: str,
        scheduled_at: datetime | None = None,
        follow_up_id: UUID | None = None,
        deliver_immediately: bool = False,
        commit: bool = False,
    ) -> Notification:
        now = utc_now()
        notification = Notification(
            patient_id=patient_id,
            follow_up_id=follow_up_id,
            notification_type=notification_type,
            message=message.strip(),
            scheduled_at=scheduled_at or now,
            delivery_status=(
                DeliveryStatus.DELIVERED if deliver_immediately else DeliveryStatus.PENDING
            ),
            delivered_at=now if deliver_immediately else None,
            is_read=False,
        )
        db.add(notification)
        if commit:
            db.commit()
            db.refresh(notification)
        return notification

    @staticmethod
    def create_notification(db: Session, *, payload: NotificationCreate) -> Notification:
        if db.get(Patient, payload.patient_id) is None:
            raise NotFoundError("Patient not found.")
        if payload.follow_up_id is not None and db.get(FollowUp, payload.follow_up_id) is None:
            raise NotFoundError("Linked follow-up record not found.")

        return NotificationService.emit_for_patient(
            db,
            patient_id=payload.patient_id,
            notification_type=payload.notification_type,
            message=payload.message,
            scheduled_at=payload.scheduled_at,
            follow_up_id=payload.follow_up_id,
            deliver_immediately=False,
            commit=True,
        )

    @staticmethod
    def list_for_actor(
        db: Session, *, actor: User, patient_id: UUID | None = None
    ) -> list[Notification]:
        stmt = select(Notification)
        if actor.role == UserRole.PATIENT:
            patient = PatientService.resolve_patient_for_actor(
                db, actor=actor, requested_patient_id=patient_id
            )
            stmt = stmt.where(Notification.patient_id == patient.id)
        elif actor.role in STAFF_ROLES:
            if patient_id is not None:
                stmt = stmt.where(Notification.patient_id == patient_id)
        else:
            raise ForbiddenError("Insufficient permissions.")
        return list(db.scalars(stmt.order_by(Notification.created_at.desc())).all())

    @staticmethod
    def update_delivery_status(
        db: Session, *, notification_id: UUID, payload: NotificationStatusUpdate
    ) -> Notification:
        notification = db.get(Notification, notification_id)
        if notification is None:
            raise NotFoundError("Notification not found.")

        notification.delivery_status = payload.delivery_status
        if payload.delivery_status == DeliveryStatus.DELIVERED:
            notification.delivered_at = utc_now()
        db.commit()
        db.refresh(notification)
        return notification

    @staticmethod
    def mark_as_read(db: Session, *, notification_id: UUID, actor: User) -> Notification:
        notification = db.get(Notification, notification_id)
        if notification is None:
            raise NotFoundError("Notification not found.")
        if actor.role == UserRole.PATIENT:
            own_patient = PatientService.get_for_user(db, user_id=actor.id)
            if notification.patient_id != own_patient.id:
                raise ForbiddenError("You do not have permission to update this notification.")
        elif actor.role not in STAFF_ROLES:
            raise ForbiddenError("Insufficient permissions.")

        notification.is_read = True
        db.commit()
        db.refresh(notification)
        return notification

    @staticmethod
    def dispatch_due_notifications(
        db: Session,
        *,
        as_of: datetime | None = None,
        include_future_for_demo: bool = False,
    ) -> list[Notification]:
        """Deliver pending scheduled notifications whose trigger window has arrived."""
        now = as_of or utc_now()
        stmt = select(Notification).where(Notification.delivery_status == DeliveryStatus.PENDING)
        if not include_future_for_demo:
            stmt = stmt.where(Notification.scheduled_at <= now)
        due = list(
            db.scalars(stmt.order_by(Notification.scheduled_at.asc()).with_for_update(skip_locked=True))
        )
        for item in due:
            item.delivery_status = DeliveryStatus.DELIVERED
            item.delivered_at = now
        if due:
            db.commit()
            for item in due:
                db.refresh(item)
        return due

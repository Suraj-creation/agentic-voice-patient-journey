from uuid import UUID

from pydantic import BaseModel

from app.agent.policies import ActionRiskTier
from app.agent.tool_registry import RegisteredTool, ToolExecutionContext
from app.modules.auth.models import UserRole
from app.modules.notifications.service import NotificationService

ALL_AUTHENTICATED_ROLES = (
    UserRole.PATIENT,
    UserRole.RECEPTIONIST,
    UserRole.DOCTOR,
    UserRole.ADMIN,
)


class GetPatientNotificationsInput(BaseModel):
    patient_id: UUID | None = None
    unread_only: bool = False


class NotificationItem(BaseModel):
    notification_id: str
    notification_type: str
    message: str
    scheduled_at: str
    delivery_status: str
    is_read: bool


class GetPatientNotificationsOutput(BaseModel):
    summary: str
    count: int
    notifications: list[NotificationItem]


class MarkNotificationReadInput(BaseModel):
    notification_id: UUID


class MarkNotificationReadOutput(BaseModel):
    summary: str
    notification_id: str
    is_read: bool


def _handle_get_patient_notifications(
    ctx: ToolExecutionContext, args: GetPatientNotificationsInput
) -> GetPatientNotificationsOutput:
    items = NotificationService.list_for_actor(
        ctx.db, actor=ctx.actor, patient_id=args.patient_id
    )
    if args.unread_only:
        items = [n for n in items if not n.is_read]
    mapped = [
        NotificationItem(
            notification_id=str(n.id),
            notification_type=n.notification_type.value,
            message=n.message,
            scheduled_at=n.scheduled_at.isoformat(),
            delivery_status=n.delivery_status.value,
            is_read=n.is_read,
        )
        for n in items
    ]
    return GetPatientNotificationsOutput(
        summary=f"Retrieved {len(mapped)} notification(s).",
        count=len(mapped),
        notifications=mapped,
    )


def _handle_mark_notification_read(
    ctx: ToolExecutionContext, args: MarkNotificationReadInput
) -> MarkNotificationReadOutput:
    updated = NotificationService.mark_as_read(
        ctx.db, notification_id=args.notification_id, actor=ctx.actor
    )
    return MarkNotificationReadOutput(
        summary="Marked notification as read.",
        notification_id=str(updated.id),
        is_read=updated.is_read,
    )


def build_notification_tools() -> list[RegisteredTool]:
    """Build RBAC-protected patient notification lookup and read acknowledgement tools."""
    return [
        RegisteredTool(
            name="get_patient_notifications",
            category="notification",
            description="Retrieve reminders and status notifications for the patient.",
            activity_label="Checking your notifications...",
            input_schema=GetPatientNotificationsInput,
            output_schema=GetPatientNotificationsOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_get_patient_notifications,
        ),
        RegisteredTool(
            name="mark_notification_read",
            category="notification",
            description="Mark an in-app notification belonging to the patient as read.",
            activity_label="Updating notification status...",
            input_schema=MarkNotificationReadInput,
            output_schema=MarkNotificationReadOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_mark_notification_read,
        ),
    ]

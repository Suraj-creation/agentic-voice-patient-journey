from app.core.exceptions import InvalidStateTransitionError
from app.modules.journeys.models import JourneyStage, JourneyStatus

# Explicit directed state transition graph across the 7 canonical stages.
ALLOWED_TRANSITIONS: dict[JourneyStage, set[JourneyStage]] = {
    JourneyStage.ENQUIRY: {
        JourneyStage.APPOINTMENT,
        JourneyStage.REGISTRATION,  # Walk-in registration directly after enquiry
    },
    JourneyStage.APPOINTMENT: {
        JourneyStage.APPOINTMENT,  # Reschedule within appointment stage
        JourneyStage.REGISTRATION,
        JourneyStage.VISIT,  # Direct check-in if registration already verified
        JourneyStage.ENQUIRY,  # Appointment cancelled -> return to enquiry
    },
    JourneyStage.REGISTRATION: {
        JourneyStage.VISIT,
        JourneyStage.APPOINTMENT,  # Booking additional appointment after registration
    },
    JourneyStage.VISIT: {
        JourneyStage.DISCHARGE,
    },
    JourneyStage.DISCHARGE: {
        JourneyStage.FOLLOW_UP,
        JourneyStage.COMPLETED,
    },
    JourneyStage.FOLLOW_UP: {
        JourneyStage.APPOINTMENT,  # Follow-up appointment booked
        JourneyStage.COMPLETED,
    },
    JourneyStage.COMPLETED: set(),  # Terminal stage (except explicit staff override)
}

TERMINAL_STATUSES: set[JourneyStatus] = {
    JourneyStatus.COMPLETED,
    JourneyStatus.CANCELLED,
}


def validate_stage_transition(
    *,
    current_stage: JourneyStage,
    current_status: JourneyStatus,
    target_stage: JourneyStage,
    allow_override: bool = False,
) -> None:
    """Validate whether transitioning from current_stage to target_stage is permitted."""
    if allow_override:
        return

    if current_status in TERMINAL_STATUSES:
        raise InvalidStateTransitionError(
            f"Journey is in terminal status '{current_status.value}' and cannot transition."
        )

    if current_status == JourneyStatus.INTERRUPTED:
        raise InvalidStateTransitionError(
            "Interrupted journey must be resumed before advancing stages."
        )

    allowed_targets = ALLOWED_TRANSITIONS.get(current_stage, set())
    if target_stage not in allowed_targets:
        raise InvalidStateTransitionError(
            f"Invalid journey transition from {current_stage.value} to {target_stage.value}."
        )


def validate_interrupt(current_status: JourneyStatus) -> None:
    """Validate that an active journey can be interrupted."""
    if current_status in TERMINAL_STATUSES:
        raise InvalidStateTransitionError(
            f"Cannot interrupt a journey in '{current_status.value}' status."
        )
    if current_status == JourneyStatus.INTERRUPTED:
        raise InvalidStateTransitionError("Journey is already interrupted.")


def validate_resume(current_status: JourneyStatus) -> None:
    """Validate that an interrupted or on-hold journey can be resumed."""
    if current_status not in {JourneyStatus.INTERRUPTED, JourneyStatus.ON_HOLD}:
        raise InvalidStateTransitionError(
            "Only interrupted or on-hold journeys can be resumed "
            f"(current: {current_status.value})."
        )

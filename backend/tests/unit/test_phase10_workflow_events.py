from app.modules.ai_assistant.schemas import WorkflowEvent, build_workflow_events


def _labels(events: list[WorkflowEvent]) -> list[tuple[str, str, str]]:
    return [(e.type, e.label, e.status) for e in events]


def test_booking_proposal_turn_events_reflect_only_what_happened() -> None:
    events = build_workflow_events(
        sender="assistant",
        intent="book_appointment",
        tool_results=[
            {
                "tool": "search_doctors",
                "success": True,
                "result": {
                    "doctors": [
                        {"specialisation": "Cardiology"},
                        {"specialisation": "Cardiology"},
                    ]
                },
            },
            {
                "tool": "check_available_slots",
                "success": True,
                "result": {"count": 6, "target_date": "2026-12-21", "slots": []},
            },
            {"tool": "create_pending_booking", "success": True, "result": {"slot_available": True}},
        ],
        proposal_status="pending",
        safety_flagged=False,
    )
    assert _labels(events) == [
        ("intent_identified", "Understood: book an appointment", "done"),
        ("tool_execution_completed", "Found 2 cardiologists", "done"),
        ("tool_execution_completed", "Found 6 open slots on Mon 21 Dec", "done"),
        ("tool_execution_completed", "Checked the slot is open", "done"),
        ("confirmation_required", "Waiting for your confirmation", "waiting"),
    ]


def test_confirmation_and_failure_events_and_no_internals() -> None:
    ok = build_workflow_events(
        sender="assistant",
        intent="book_appointment",
        tool_results=[
            {
                "tool": "confirm_appointment_booking",
                "success": True,
                "result": {"appointment": {"appointment_id": "abcdef12-0000-0000"}},
            }
        ],
        proposal_status=None,
        safety_flagged=False,
    )
    assert _labels(ok)[1:] == [
        ("tool_execution_completed", "Slot re-checked", "done"),
        ("booking_confirmed", "Appointment booked — ID abcdef12", "done"),
    ]
    failed = build_workflow_events(
        sender="assistant",
        intent="book_appointment",
        tool_results=[
            {
                "tool": "confirm_appointment_booking",
                "success": False,
                "error": "internal stack detail",
                "error_type": "ConflictError",
            }
        ],
        proposal_status="failed",
        safety_flagged=False,
    )
    assert ("tool_execution_failed", "Slot no longer available", "failed") in _labels(failed)
    assert "internal" not in " ".join(e.label for e in failed)


def test_patient_messages_and_unknown_intents_have_no_events() -> None:
    assert (
        build_workflow_events(
            sender="patient",
            intent="book_appointment",
            tool_results=[],
            proposal_status=None,
            safety_flagged=False,
        )
        == []
    )
    assert (
        build_workflow_events(
            sender="assistant",
            intent="general_guidance",
            tool_results=[],
            proposal_status=None,
            safety_flagged=False,
        )
        == []
    )
    safety = build_workflow_events(
        sender="assistant",
        intent="medical_concern",
        tool_results=[],
        proposal_status=None,
        safety_flagged=True,
    )
    assert [e.type for e in safety] == ["intent_identified", "human_escalation_required"]

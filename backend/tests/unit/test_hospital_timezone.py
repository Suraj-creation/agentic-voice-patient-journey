"""Availability windows are hospital wall-clock (Asia/Kolkata); slots/appointments are UTC."""

from datetime import date, datetime, timezone

import pytest
from sqlalchemy.orm import Session

from app.agent.graph import _format_slot_label, _format_when
from app.core.exceptions import ValidationDomainError
from app.modules.ai_assistant.schemas import ChatMessageRead
from app.modules.appointments.schemas import AppointmentCreate
from app.modules.appointments.service import AppointmentService
from tests.unit.test_phase10_booking_safety import IST, _Chat, _env

MONDAY = date(2026, 12, 21)


def _utc(h: int, m: int = 0) -> datetime:
    return datetime(2026, 12, 21, h, m, tzinfo=timezone.utc)


def test_window_is_hospital_local_slots_and_booking_are_real_utc(db_session: Session) -> None:
    env = _env(db_session)  # Monday 14:00-17:00, 30 min
    slots = AppointmentService.get_available_slots(
        db_session, target_date=MONDAY, doctor_id=env["rao"].id
    )
    assert [s.scheduled_at for s in slots][0] == _utc(8, 30)  # 14:00 IST
    assert [s.scheduled_at for s in slots][-1] == _utc(11, 0)  # 16:30 IST
    assert len(slots) == 6

    # 03:30Z == 09:00 IST: outside the 14:00-17:00 window
    with pytest.raises(ValidationDomainError, match="outside"):
        AppointmentService.book_appointment(
            db_session,
            actor=env["alice"],
            payload=AppointmentCreate(doctor_id=env["rao"].id, scheduled_at=_utc(3, 30)),
        )
    appt = AppointmentService.book_appointment(
        db_session,
        actor=env["alice"],
        payload=AppointmentCreate(doctor_id=env["rao"].id, scheduled_at=_utc(8, 30)),
    )
    assert appt.scheduled_at.replace(tzinfo=timezone.utc) == _utc(8, 30)
    left = AppointmentService.get_available_slots(
        db_session, target_date=MONDAY, doctor_id=env["rao"].id
    )
    assert _utc(8, 30) not in [s.scheduled_at for s in left]


def test_slot_lookup_uses_hospital_local_date(db_session: Session) -> None:
    env = _env(db_session)
    # Windows are Monday-only: nothing on the Sunday before.
    assert not AppointmentService.get_available_slots(
        db_session, target_date=date(2026, 12, 20), doctor_id=env["rao"].id
    )
    # A booking at 16:30 IST (11:00Z) is on the same local day and is excluded from that day.
    AppointmentService.book_appointment(
        db_session,
        actor=env["alice"],
        payload=AppointmentCreate(doctor_id=env["rao"].id, scheduled_at=_utc(11, 0)),
    )
    slots = AppointmentService.get_available_slots(
        db_session, target_date=MONDAY, doctor_id=env["rao"].id
    )
    assert len(slots) == 5


def test_agent_labels_are_hospital_time() -> None:
    assert _format_slot_label(_utc(8, 30).isoformat()) == "Mon 21 Dec, 2:00 PM"
    assert _format_when(_utc(8, 30).isoformat()) == "Monday, 21 December at 2:00 PM"


def test_offered_slots_match_reply_text_and_book_the_right_instant(db_session: Session) -> None:
    env = _env(db_session)
    chat = _Chat(db_session, env["alice"])
    reply = chat.say("book a cardiologist")
    assert "Which doctor would you like to see?" in reply.content
    reply = chat.say("Dr. Vikram Mehta, next Monday afternoon")
    read = ChatMessageRead.model_validate(reply)
    offered = read.offered_slots
    assert [o.scheduled_at for o in offered] == [
        _utc(8, 30),
        _utc(9, 0),
        _utc(9, 30),
        _utc(10, 0),
        _utc(10, 30),
        _utc(11, 0),
    ]
    labels = ["2:00 PM", "2:30 PM", "3:00 PM", "3:30 PM", "4:00 PM", "4:30 PM"]
    assert [o.label for o in offered] == labels
    assert ", ".join(labels) in reply.content
    assert all(o.doctor_name == "Dr. Vikram Mehta" for o in offered)

    # clicking a button sends "Book the <label> slot"
    reply = chat.say(f"Book the {offered[1].label} slot")
    assert reply.action_proposal is not None
    assert "2:30 PM" in reply.content
    chat.say("yes, book it")
    (appt,) = chat.appointments()
    assert appt.scheduled_at.replace(tzinfo=timezone.utc) == offered[1].scheduled_at
    assert appt.scheduled_at.replace(tzinfo=timezone.utc).astimezone(IST).hour == 14


def test_fresh_doctor_search_ignores_previously_chosen_doctor(db_session: Session) -> None:
    env = _env(db_session)
    chat = _Chat(db_session, env["alice"])
    chat.say("book a cardiologist")
    chat.say("Dr. Vikram Mehta, next Monday afternoon")
    reply = chat.say("Which cardiologists do you have?")
    assert "Ananya Rao" in reply.content and "Vikram Mehta" in reply.content

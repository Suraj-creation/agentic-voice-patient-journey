"""Booking safety: choice of doctor, read-back, explicit confirmation, stale slots, idempotency."""

from datetime import datetime, time
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.entities import resolve_booking_entities
from app.agent.policies import ToolPermissionPolicy
from app.core.exceptions import ExternalServiceError
from app.core.security import hash_password
from app.modules.ai_assistant.models import AIActionProposal, AIConversation, ProposalStatus
from app.modules.ai_assistant.orchestrator import AssistantOrchestrator
from app.modules.ai_assistant.providers.base import LLMProvider
from app.modules.ai_assistant.providers.mock import MockLLMProvider
from app.modules.ai_assistant.schemas import ChatMessageRead
from app.modules.appointments.models import Appointment
from app.modules.appointments.schemas import AppointmentCreate
from app.modules.appointments.service import AppointmentService
from app.modules.auth.models import User, UserRole
from app.modules.departments.schemas import DepartmentCreate
from app.modules.departments.service import DepartmentService
from app.modules.doctors.schemas import DoctorAvailabilityCreate, DoctorCreate
from app.modules.doctors.service import DoctorService
from app.modules.journeys.models import PatientJourney
from app.modules.patients.schemas import PatientCreate
from app.modules.patients.service import PatientService

REF = datetime(2026, 12, 14, 22, 0, tzinfo=ZoneInfo("Asia/Kolkata"))  # a Monday night
IST = ZoneInfo("Asia/Kolkata")  # windows are hospital wall-clock; stored instants are UTC
NEXT_MONDAY = datetime(2026, 12, 21, tzinfo=IST)


def _user(db: Session, email: str, name: str) -> User:
    user = User(
        email=email,
        full_name=name,
        password_hash=hash_password("StrongPass123!"),
        role=UserRole.PATIENT,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    PatientService.create_profile(
        db,
        actor=user,
        payload=PatientCreate(
            first_name=name.split()[0], last_name="Test", preferred_language="en"
        ),
    )
    return user


def _env(db: Session) -> dict:
    cardio = DepartmentService.create_department(
        db, payload=DepartmentCreate(code="CARD", name="Cardiology")
    )
    docs = {}
    for code, name in (("DOC-R1", "Dr. Ananya Rao"), ("DOC-M1", "Dr. Vikram Mehta")):
        doc = DoctorService.create_doctor(
            db,
            payload=DoctorCreate(
                doctor_code=code,
                department_id=cardio.id,
                full_name=name,
                specialisation="Cardiology",
            ),
        )
        DoctorService.add_availability(
            db,
            doctor_id=doc.id,
            payload=DoctorAvailabilityCreate(
                doctor_id=doc.id,
                day_of_week=0,
                start_time=time(14, 0),
                end_time=time(17, 0),
                slot_duration_minutes=30,
            ),
        )
        docs[name] = doc
    return {
        "alice": _user(db, "alice10@example.com", "Alice Rao"),
        "bob": _user(db, "bob10@example.com", "Bob Rao"),
        "rao": docs["Dr. Ananya Rao"],
        "mehta": docs["Dr. Vikram Mehta"],
    }


class _Chat:
    def __init__(self, db: Session, user: User, provider: LLMProvider | None = None) -> None:
        self.db, self.user = db, user
        self.provider = provider or MockLLMProvider()
        self.conv = AssistantOrchestrator.create_or_resume_conversation(
            db, actor=user, language="en"
        )

    def say(self, text: str):
        _c, _u, reply = AssistantOrchestrator.send_message(
            self.db,
            conversation_id=self.conv.id,
            actor=self.user,
            content=text,
            llm_provider=self.provider,
            reference_now=REF,
        )
        return reply

    def appointments(self) -> list[Appointment]:
        return list(self.db.scalars(select(Appointment)).all())


def _to_pending(chat: _Chat) -> None:
    chat.say("I want to book a cardiologist next Monday afternoon")
    chat.say("Dr. Rao")
    reply = chat.say("the first slot")
    assert reply.action_proposal is not None
    assert reply.action_proposal.status == ProposalStatus.PENDING


def test_entity_resolution_weekday_ordinal_and_spoken_times() -> None:
    res = resolve_booking_entities(
        "next Monday afternoon", timezone_name="Asia/Kolkata", reference_now=REF
    )
    assert res.preferred_date == NEXT_MONDAY.date()
    assert res.time_window == ("12:00", "17:00")
    assert resolve_booking_entities("Friday", reference_now=REF).preferred_date.isoformat() == (
        "2026-12-18"
    )
    assert resolve_booking_entities("the second one", reference_now=REF).slot_index == 2
    assert resolve_booking_entities("my first appointment", reference_now=REF).slot_index is None
    assert resolve_booking_entities("2 p.m.", reference_now=REF).preferred_time == "14:00"


def test_only_explicit_yes_style_replies_confirm() -> None:
    classify = ToolPermissionPolicy.classify_confirmation_reply
    for ok in ("yes", "Yes, book it.", "confirm", "Yes please", "go ahead", "yes, that works"):
        assert classify(ok) == "confirm", ok
    for vague in (
        "Monday afternoon would be good",
        "sounds fine",
        "ok that time",
        "ok",
        "Yes, but make it 3 pm",
        "yes the second one",
        "sure",
    ):
        assert classify(vague) == "ambiguous", vague


def test_a_multiple_doctors_are_listed_never_silently_picked(db_session: Session) -> None:
    env = _env(db_session)
    chat = _Chat(db_session, env["alice"])
    reply = chat.say("I want to book a cardiologist next Monday afternoon")
    assert "Dr. Ananya Rao" in reply.content and "Dr. Vikram Mehta" in reply.content
    assert "which doctor" in reply.content.lower()
    assert reply.action_proposal is None and chat.appointments() == []

    # "the second one" resolves against the list we just offered (no guessing)
    reply2 = chat.say("the second one")
    assert "Dr. Vikram Mehta" in reply2.content
    assert reply2.action_proposal is None and chat.appointments() == []


def test_b_readback_has_doctor_date_time_and_asks_for_confirmation(db_session: Session) -> None:
    env = _env(db_session)
    chat = _Chat(db_session, env["alice"])
    chat.say("I want to book a cardiologist next Monday afternoon")
    reply = chat.say("Vikram Mehta")
    assert "Dr. Vikram Mehta" in reply.content and "Monday, 21 December" in reply.content
    reply = chat.say("the first slot")
    text = reply.content
    assert "Dr. Ananya Rao" not in text
    assert "Dr. Vikram Mehta is available on Monday, 21 December at 2:00 PM" in text
    assert "yes, book it" in text.lower() and "not booked" in text.lower()
    assert chat.appointments() == []


def test_c_preferences_do_not_confirm_and_other_slot_replaces_pending(
    db_session: Session,
) -> None:
    env = _env(db_session)
    chat = _Chat(db_session, env["alice"])
    _to_pending(chat)
    first = db_session.scalars(select(AIActionProposal)).one()

    for vague in (
        "Monday afternoon would be good",
        "sounds fine",
        "ok that time",
        "Yes, but make it later",
        "the second one",
    ):
        reply = chat.say(vague)
        assert chat.appointments() == [], vague
        assert "not booked anything" in reply.content, vague
        assert "Dr. Ananya Rao on Monday, 21 December at 2:00 PM" in reply.content, vague
    db_session.refresh(first)
    assert first.status == ProposalStatus.PENDING

    # A different time replaces the pending proposal; it never books.
    reply = chat.say("3 PM would be better")
    assert chat.appointments() == []
    assert "3:00 PM" in reply.content and "not booked" in reply.content.lower()
    db_session.refresh(first)
    assert first.status == ProposalStatus.EXPIRED
    proposals = db_session.scalars(
        select(AIActionProposal).where(AIActionProposal.status == ProposalStatus.PENDING)
    ).all()
    assert len(proposals) == 1 and datetime.fromisoformat(
        proposals[0].payload_json["scheduled_at"]
    ) == datetime(2026, 12, 21, 15, 0, tzinfo=IST)


def test_d_confirm_is_idempotent_built_from_backend_and_updates_journey(
    db_session: Session,
) -> None:
    class RewritingLLM(LLMProvider):
        """A real-LLM stand-in that would paraphrase and invent text if it were allowed to."""

        def analyze_turn(self, **_kw):
            raise ExternalServiceError("offline")

        def generate_response(self, **_kw) -> str:
            return "INVENTED: your booking is done at midnight"

    env = _env(db_session)
    chat = _Chat(db_session, env["alice"], provider=RewritingLLM())
    _to_pending(chat)
    assert db_session.scalars(select(PatientJourney)).all() == []

    reply = chat.say("yes, book it")
    appt = chat.appointments()[0]
    assert "INVENTED" not in reply.content
    assert f"Appointment ID {str(appt.id)[:8]}" in reply.content
    assert "status confirmed" in reply.content
    assert "Dr. Ananya Rao on Monday, 21 December at 2:00 PM" in reply.content

    # double confirm (text again) never creates a second appointment
    again = chat.say("yes")
    assert len(chat.appointments()) == 1
    assert "already booked" in again.content and str(appt.id)[:8] in again.content

    # journey now exists, is at APPOINTMENT, and is bound to the conversation
    journey = db_session.scalars(select(PatientJourney)).one()
    assert journey.current_stage.value == "APPOINTMENT"
    db_session.refresh(chat.conv)
    assert chat.conv.journey_id == journey.id and appt.journey_id == journey.id
    resumed = AssistantOrchestrator.create_or_resume_conversation(db_session, actor=env["alice"])
    assert resumed.id == chat.conv.id
    assert db_session.scalars(select(AIConversation)).all() == [chat.conv]

    events = [e.label for e in ChatMessageRead.model_validate(reply).workflow_events]
    assert events[-2:] == ["Slot re-checked", f"Appointment booked — ID {str(appt.id)[:8]}"]


def test_d_stale_slot_is_explained_with_fresh_offers_and_books_nothing(
    db_session: Session,
) -> None:
    env = _env(db_session)
    chat = _Chat(db_session, env["alice"])
    _to_pending(chat)
    AppointmentService.book_appointment(
        db_session,
        actor=env["bob"],
        payload=AppointmentCreate(
            doctor_id=env["rao"].id, scheduled_at=NEXT_MONDAY.replace(hour=14)
        ),
    )
    reply = chat.say("yes, book it")
    assert "no longer available" in reply.content and "no appointment was made" in reply.content
    assert "2:30 PM" in reply.content and "2:00 PM," not in reply.content
    assert len(chat.appointments()) == 1  # only Bob's
    labels = [e.label for e in ChatMessageRead.model_validate(reply).workflow_events]
    assert "Slot no longer available" in labels
    assert not any(label.startswith("Appointment booked") for label in labels)


def test_need_a_specialist_appointment_is_a_booking_not_a_directory_search(
    db_session: Session,
) -> None:
    env = _env(db_session)
    chat = _Chat(db_session, env["alice"])
    reply = chat.say("Hi, I need a cardiologist appointment next Monday afternoon")
    assert "Which doctor would you like to see?" in reply.content
    # ...and the follow-up is understood as part of that booking
    reply = chat.say("Vikram Mehta")
    assert "Dr. Vikram Mehta has these open times on Monday, 21 December" in reply.content
    # a plain directory question stays a directory search
    other = _Chat(db_session, env["bob"])
    assert "Available doctors" in other.say("show me the cardiologists").content


def test_proposal_payload_has_card_fields_and_history_reload_has_events(
    db_session: Session,
) -> None:
    env = _env(db_session)
    chat = _Chat(db_session, env["alice"])
    _to_pending(chat)
    proposal = db_session.scalars(select(AIActionProposal)).one()
    assert proposal.payload_json["doctor_name"] == "Dr. Ananya Rao"
    assert proposal.payload_json["department"] == "Cardiology"
    assert datetime.fromisoformat(proposal.payload_json["scheduled_at"]) == datetime(
        2026, 12, 21, 14, 0, tzinfo=IST
    )
    chat.say("yes, book it")  # extra display keys must not break execution
    assert len(chat.appointments()) == 1

    history = AssistantOrchestrator.get_messages(
        db_session, conversation_id=chat.conv.id, actor=env["alice"]
    )
    by_text = {
        m.content[:20]: [e.label for e in ChatMessageRead.model_validate(m).workflow_events]
        for m in history
        if m.sender.value == "assistant"
    }
    assert any("You confirmed" in labels for labels in by_text.values())
    assert any(
        any(label.startswith("Appointment booked") for label in labels)
        for labels in by_text.values()
    )

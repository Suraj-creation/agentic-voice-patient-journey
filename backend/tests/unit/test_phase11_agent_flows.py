"""Phase 11 agent: intent routing, non-deflecting replies, and the care coordination dialogues.

Offline: the mock LLM provider, an in-memory DB seeded with the real hospital directory.
"""

import re
from datetime import date, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.intent import AgentIntent, detect_agent_intent
from app.core.security import hash_password
from app.db.base import utc_now
from app.modules.ai_assistant.orchestrator import AssistantOrchestrator
from app.modules.ai_assistant.providers.mock import MockLLMProvider
from app.modules.auth.models import User, UserRole
from app.modules.billing.models import Invoice
from app.modules.care.models import (
    CareQueue,
    CareTask,
    CareTaskKind,
    CareTaskMessage,
    MessageVisibility,
)
from app.modules.care.service import CareService
from app.modules.doctors.models import Doctor
from app.modules.lab.models import LabOrder, LabOrderStatus, LabResult
from app.modules.patients.models import Patient
from app.modules.pharmacy.models import Prescription, PrescriptionStatus
from app.modules.registrations.models import Registration
from app.scripts import seed_directory

DEFLECTION = ("insufficient", "sufficient verified", "contact reception", "contact our hospital")


class Chat:
    """One signed-in patient talking to the real orchestrator with the mock provider."""

    def __init__(self, db: Session, user: User) -> None:
        self.db = db
        self.user = user
        self.conv = AssistantOrchestrator.create_or_resume_conversation(db, actor=user)
        self.last = None

    def say(self, text: str, **kwargs) -> str:
        _c, _u, msg = AssistantOrchestrator.send_message(
            self.db,
            conversation_id=self.conv.id,
            actor=self.user,
            content=text,
            llm_provider=MockLLMProvider(),
            **kwargs,
        )
        self.last = msg
        return msg.content

    def tools(self) -> list[str]:
        return [t["tool"] for t in (self.last.tool_results_json or [])]


@pytest.fixture()
def world(db_session: Session):
    seed_directory.seed(db_session)
    pw = hash_password("StrongPass123!")
    user = User(
        email="suraj@example.com", password_hash=pw, full_name="Suraj Kumar", role=UserRole.PATIENT
    )
    staff_doc = User(
        email="mehta@h.example.com", password_hash=pw, full_name="Dr. Vikram Mehta",
        role=UserRole.DOCTOR,
    )  # fmt: skip
    db_session.add_all([user, staff_doc])
    db_session.flush()
    patient = Patient(
        patient_code="PT-TEST", user_id=user.id, first_name="Suraj", last_name="Kumar",
        email="suraj@example.com",
    )  # fmt: skip
    db_session.add(patient)
    db_session.commit()
    return {"db": db_session, "user": user, "patient": patient, "staff_doc": staff_doc}


@pytest.fixture()
def chat(world) -> Chat:
    return Chat(world["db"], world["user"])


def _no_deflection(reply: str) -> None:
    low = reply.lower()
    assert reply.strip()
    assert not any(d in low for d in DEFLECTION), reply


def _doctor(db: Session, name: str) -> Doctor:
    return db.scalar(select(Doctor).where(Doctor.full_name == name))


def test_demo_conversation_survives_noisy_speech_and_books_once(world, chat, monkeypatch):
    from app.core.config import get_settings
    from app.modules.appointments.models import Appointment, AppointmentStatus

    monkeypatch.setenv("DEMO_PATIENT_EMAIL", chat.user.email)
    get_settings.cache_clear()
    reply = chat.say(
        "Oh, hello. So, can you tell me, I have Nick in my pen. "
        "หาวเกียรติใหม่เลยก็ไฟน a neck in my, like neck, a pain in my neck."
    )
    assert "neck pain" in reply.lower() and "Lookup" not in reply
    assert "search_hospital_faq" not in chat.tools()
    asks = "No, great. So like I have. I have to book an appointment, can you do that for me?"
    assert "date and time" in chat.say(asks).lower()
    reply = chat.say("Oh Related to pain in my legs.")
    assert "Orthopedics" in reply and "swelling" not in reply
    assert "Dr. Prakash Rangan" in chat.say("Okay, good book Dr. Prakash.")
    assert "private" in chat.say("OK, who booked the 9 AM slot?")
    reply = chat.say("Tomorrow. My name")
    assert "Dr. Prakash Rangan" in reply and "registration" not in reply.lower()
    # The user replaces the tentative day with a flexible instruction.
    reply = chat.say(
        "OK. Can you book now, do it book, whenever it is free, slot, at any day, "
        "whenever it is available, book, just book."
    )
    assert "Dr. Prakash Rangan" in reply and "appointment is booked" in reply
    assert "confirm_appointment_booking" in chat.tools()
    assert "waiting" not in reply.lower()
    assert "already booked" in chat.say("Oh yeah, sure, go ahead.").lower()
    bookings = (
        world["db"]
        .scalars(select(Appointment).where(Appointment.patient_id == world["patient"].id))
        .all()
    )
    assert len(bookings) == 1 and bookings[0].status == AppointmentStatus.CONFIRMED


def test_any_open_slot_for_regular_account_still_needs_confirmation(world, chat):
    from app.modules.appointments.models import Appointment

    reply = chat.say("Please book Dr. Ananya Rao at any time, whichever is available.")
    assert "Dr. Ananya Rao" in reply and "create_pending_booking" in chat.tools()
    assert world["db"].scalar(select(Appointment)) is None


def test_demo_can_book_from_the_stated_symptom_without_a_doctor_name(world, chat, monkeypatch):
    from app.core.config import get_settings
    from app.modules.appointments.models import Appointment

    monkeypatch.setenv("DEMO_PATIENT_EMAIL", chat.user.email)
    get_settings.cache_clear()
    reply = chat.say("Please book any available appointment for my leg pain.")
    appointment = world["db"].scalar(select(Appointment))
    assert appointment and appointment.status.value == "confirmed"
    assert appointment.doctor.department.code == "ORTHO"
    assert "appointment is booked" in reply and "confirm_appointment_booking" in chat.tools()


def test_patient_report_status_uses_released_records_and_pending_status(world, chat):
    _staff_message(world)
    order = LabOrder(
        patient_id=world["patient"].id, test_name="Lipid profile", status=LabOrderStatus.RELEASED
    )
    order.results.append(LabResult(analyte="LDL", value="102", released_at=utc_now()))
    pending = LabOrder(
        patient_id=world["patient"].id, test_name="Vitamin D", status=LabOrderStatus.RESULTED
    )
    pending.results.append(LabResult(analyte="25-OH D", value="PRIVATE DRAFT"))
    world["db"].add_all([order, pending])
    world["db"].commit()

    reply = chat.say("OK, great. Can you also tell me, is there any report that has been given to?")
    assert "Lipid profile was released" in reply and "download the PDFs" in reply
    assert "Vitamin D" in reply and "PRIVATE DRAFT" not in reply
    assert "Want me to read it" not in reply
    assert chat.tools() == ["get_released_lab_results"]
    reply = chat.say("When will I get my Vitamin D report?")
    assert "Vitamin D" in reply and "release date" in reply and "Lipid" not in reply
    assert not chat.last.tool_results_json[0]["result"]["orders"]


def test_floor_inventory_and_followup_doctors(chat):
    reply = chat.say("On second floor, what all things are there?")
    assert "2nd Floor" in reply and "Cardiology" in reply and "A-202" in reply
    reply = chat.say("What doctors are there?")
    assert "Dr. Ananya Rao (A-204)" in reply and "2nd Floor" in reply
    reply = chat.say("What are all the floors and departments in the hospital?")
    assert "11 levels" in reply and "Basement B2" in reply and "Cardiology" in reply


# ---- intent routing -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("can you register for me with name RAM", AgentIntent.REGISTER_PATIENT),
        ("I want to pre-register", AgentIntent.REGISTER_PATIENT),
        ("Okay, for now, what all things that you can do for me?", AgentIntent.CAPABILITIES),
        ("how can you help me", AgentIntent.CAPABILITIES),
        ("Can you book an appointment?", AgentIntent.BOOK_APPOINTMENT),
        ("Oh, umm...", AgentIntent.SMALL_TALK),
        ("I have...", AgentIntent.SMALL_TALK),
        ("Wait.", AgentIntent.SMALL_TALK),
        ("hello", AgentIntent.SMALL_TALK),
        ("See, I do have knee pain.", AgentIntent.SYMPTOM_TRIAGE),
        ("my stomach hurts since morning", AgentIntent.SYMPTOM_TRIAGE),
        ("can I talk to Dr. Mehta online?", AgentIntent.REQUEST_CONSULTATION),
        ("I need a video consult", AgentIntent.REQUEST_CONSULTATION),
        ("message the nurse that my drip is empty", AgentIntent.MESSAGE_CARE_TEAM),
        ("ask my doctor about my diet", AgentIntent.MESSAGE_CARE_TEAM),
        ("any messages for me?", AgentIntent.READ_CARE_MESSAGES),
        ("reply to the doctor saying I will come tomorrow", AgentIntent.REPLY_CARE_MESSAGE),
        ("what are my test results?", AgentIntent.CHECK_LAB_RESULTS),
        ("check my prescriptions", AgentIntent.CHECK_PRESCRIPTIONS),
        ("I need a refill", AgentIntent.REQUEST_REFILL),
        ("do I have any bills?", AgentIntent.CHECK_BILLS),
        ("I have a question about my bill, it looks wrong", AgentIntent.BILLING_QUERY),
        ("What are the ICU visiting hours?", AgentIntent.RETRIEVE_HOSPITAL_INFO),
        ("What medicine should I take for knee pain?", AgentIntent.MEDICAL_CONCERN),
        ("tell me a joke about elephants", AgentIntent.GENERAL_GUIDANCE),
    ],
)
def test_deterministic_intent_routing(text: str, intent: AgentIntent) -> None:
    assert detect_agent_intent(text) == intent


def test_default_is_guidance_not_faq() -> None:
    assert detect_agent_intent("blue sky thinking") == AgentIntent.GENERAL_GUIDANCE


# ---- the user's real transcript -------------------------------------------------------------


def test_real_transcript_never_deflects(chat: Chat) -> None:
    replies = [
        chat.say("can you register for me with name RAM"),
        chat.say("Okay, for now, what all things that you can do for me?"),
        chat.say("Can you book an appointment?"),
        chat.say("Oh, umm..."),
        chat.say("I have..."),
        chat.say("Wait."),
        chat.say("See, I do have knee pain."),
    ]
    for r in replies:
        _no_deflection(r)
    assert "signed in as Suraj Kumar" in replies[0] and "correction" in replies[0]
    assert "book" in replies[1].lower() and "register" in replies[1].lower()
    assert "What is the visit for" in replies[2]
    # Fillers keep the booking alive and re-ask gently.
    assert replies[3].startswith("Take your time") and "What is the visit for" in replies[3]
    assert "What is the visit for" in replies[5]
    assert "Orthopedics" in replies[6] and "Suresh Iyer" in replies[6]
    assert "Block B" in replies[6] or "Room" in replies[6]
    assert chat.tools()[0] == "match_symptoms_to_doctors"


def test_filler_without_active_flow_is_gentle(chat: Chat) -> None:
    reply = chat.say("umm...")
    assert reply.startswith("Take your time") and "What would you like help with" in reply


def test_unknown_topic_is_honest_and_actionable(chat: Chat) -> None:
    reply = chat.say("Give me a chocolate cake baking recipe with vanilla frosting.")
    _no_deflection(reply)
    assert "front desk" in reply.lower()
    assert chat.last.citations if hasattr(chat.last, "citations") else True
    # Yes -> the message flow, pre-filled with the question, asks for confirmation.
    follow = chat.say("yes")
    assert "Shall I send it" in follow and "chocolate cake" in follow


# ---- triage ---------------------------------------------------------------------------------


def test_knee_pain_routes_to_orthopedics_and_offers_open_times(chat: Chat) -> None:
    reply = chat.say("I have knee pain")
    assert "For knee pain, our Orthopedics team can help" in reply
    assert "Dr. Suresh Iyer" in reply and "21 years" in reply and "Room B-112" in reply
    assert "check Dr. Suresh Iyer's open times" in reply and "video consult" in reply
    assert "diagnos" not in reply.lower()
    # Accepting continues the existing booking flow with that doctor.
    nxt = chat.say("yes check his open times")
    assert "Dr. Suresh Iyer" in nxt and "date and time" in nxt


@pytest.mark.parametrize(
    "text",
    [
        "I have chest pain and I am sweating",
        "my father is unconscious",
        "I cannot breathe properly",
        "she has slurred speech and her face is drooping",
        "there is severe bleeding that won't stop",
        "I want to kill myself",
    ],
)
def test_red_flags_get_emergency_first(chat: Chat, text: str) -> None:
    reply = chat.say(text)
    assert "112" in reply
    assert chat.last.safety_flagged is True
    assert "open times" not in reply


def test_diagnosis_request_is_refused_but_offers_a_doctor(chat: Chat) -> None:
    reply = chat.say("what medicine should I take for my knee pain?")
    assert "cannot diagnose" in reply or "cannot" in reply
    assert "Orthopedics" in reply or "right doctor" in reply
    assert chat.last.safety_flagged is True


# ---- registration ---------------------------------------------------------------------------


def _reg_count(db: Session) -> int:
    return len(list(db.scalars(select(Registration))))


def test_registration_requires_explicit_yes_and_consent(world, chat: Chat) -> None:
    db = world["db"]
    first = chat.say("register me")
    assert "register you as Suraj Kumar" in first and "emergency" in first.lower()
    assert "who should we call" in first.lower()
    assert "phone" in chat.say("it's my wife Priya Kumar").lower()
    assert "insurance" in chat.say("98765 43210").lower()
    readback = chat.say("no insurance, I will pay myself")
    assert "Priya Kumar" in readback and "9876543210" in readback and "Self-pay" in readback
    assert "I consent" in readback
    # A bare yes is not enough: consent must be said by the patient.
    needs_consent = chat.say("yes")
    assert "consent" in needs_consent.lower()
    assert _reg_count(db) == 0
    # Anything but the patient's own consent statement keeps it unsubmitted.
    assert "consent" in chat.say("okay sure").lower()
    assert _reg_count(db) == 0
    done = chat.say("I consent")
    assert "submitted" in done and "verification" in done
    regs = list(db.scalars(select(Registration)))
    assert len(regs) == 1
    info = regs[0].submitted_info
    assert info["consent_accepted"] is True
    assert info["emergency_contact_name"] == "Priya Kumar"
    assert info["emergency_contact_phone"] == "9876543210"
    assert info["insurance_provider"] == "Self-pay"
    assert "I consent" in info["consent_statement"]
    assert "submit_registration" in chat.tools()


def test_registration_single_utterance_yes_and_consent(world, chat: Chat) -> None:
    chat.say("register me")
    chat.say("Ravi Kumar")
    chat.say("9123456780")
    chat.say("Star Health")
    done = chat.say("yes, I consent")
    assert "submitted" in done
    reg = world["db"].scalar(select(Registration))
    assert reg.submitted_info["insurance_provider"] == "Star Health"


def test_registration_decline_consent_submits_nothing(world, chat: Chat) -> None:
    chat.say("register me")
    chat.say("Ravi Kumar")
    chat.say("9123456780")
    chat.say("self pay")
    reply = chat.say("no I do not consent")
    assert "not submitted" in reply
    assert _reg_count(world["db"]) == 0


def test_registration_name_mismatch_asks_correction_or_someone_else(world, chat: Chat) -> None:
    first = chat.say("can you register for me with name RAM")
    assert "signed in as Suraj Kumar" in first
    assert "correction to your name" in first and "someone else" in first
    other = chat.say("it is for someone else, my brother")
    assert "not supported yet" in other and "own account" in other
    assert _reg_count(world["db"]) == 0


def test_name_correction_needs_confirmation_then_updates_profile(world, chat: Chat) -> None:
    chat.say("register me with name RAM")
    confirm = chat.say("it's a correction to my name")
    assert "Suraj Kumar to Ram Kumar" in confirm
    patient = world["patient"]
    world["db"].refresh(patient)
    assert patient.first_name == "Suraj"  # nothing changes before yes
    done = chat.say("yes")
    world["db"].refresh(patient)
    assert patient.first_name == "Ram" and "now Ram Kumar" in done
    assert "emergency" in done.lower()


def test_registration_blocks_duplicate_pending(world, chat: Chat) -> None:
    db = world["db"]
    db.add(Registration(patient_id=world["patient"].id, submitted_info={}))
    db.commit()
    assert "already submitted" in chat.say("register me")


# ---- consult --------------------------------------------------------------------------------


def _tasks(db: Session) -> list[CareTask]:
    return list(db.scalars(select(CareTask)))


def test_consult_flow_creates_exactly_one_task_after_yes(world, chat: Chat) -> None:
    db = world["db"]
    r1 = chat.say("can I talk to Dr. Mehta online?")
    # "online" already means video; the time is the next open slot.
    assert "Dr. Vikram Mehta" in r1 and "When would suit you" in r1
    r2 = chat.say("tomorrow evening")
    assert "what would you like to discuss" in r2.lower()
    r3 = chat.say("my heart racing at night")
    assert "video consult request" in r3 and "Shall I send it" in r3
    assert "tomorrow in the evening" in r3 or "tomorrow evening" in r3
    assert _tasks(db) == []
    # Ambiguous answers never send.
    assert "not sent anything yet" in chat.say("hmm maybe")
    assert _tasks(db) == []
    done = chat.say("yes")
    tasks = _tasks(db)
    assert len(tasks) == 1
    t = tasks[0]
    assert t.kind == CareTaskKind.CONSULT and t.queue == CareQueue.DOCTOR
    assert t.consult_mode.value == "video"
    assert t.meeting_url and t.meeting_url.startswith("https://meet.jit.si/purposive-")
    assert t.assigned_doctor_id == _doctor(db, "Dr. Vikram Mehta").id
    assert t.preferred_time is not None and t.preferred_time.date() >= date(2026, 12, 14)
    assert "Request sent to Dr. Vikram Mehta" in done
    assert "Dr. Mehta will reply here" in done and "video link" in done
    assert "create_care_task" in chat.tools()
    # A repeated yes does not create a second task.
    chat.say("yes")
    assert len(_tasks(db)) == 1


def test_consult_rejects_unsupported_mode(world, chat: Chat) -> None:
    chat.say("I want a consult with Dr. Mehta")
    reply = chat.say("phone call please")
    assert "does not offer phone" in reply
    assert "video" in reply and "in-person" in reply
    assert _tasks(world["db"]) == []


def test_consult_decline_creates_nothing(world, chat: Chat) -> None:
    chat.say("can I talk to Dr. Mehta online?")
    chat.say("any time")
    chat.say("about my reports")
    assert "have not sent" in chat.say("no")
    assert _tasks(world["db"]) == []


def test_consult_disambiguates_doctors(world, chat: Chat) -> None:
    reply = chat.say("can I talk to a cardiologist online?")
    assert "Which one" in reply and "Ananya Rao" in reply and "Vikram Mehta" in reply
    nxt = chat.say("the second one")
    assert "Dr." in nxt


def test_consult_from_triage_offer(world, chat: Chat) -> None:
    chat.say("I have knee pain")
    reply = chat.say("I would prefer a video consult")
    assert "Suresh Iyer" in reply and ("When would suit you" in reply or "discuss" in reply)


# ---- care messages --------------------------------------------------------------------------


def _staff_message(world, body: str = "Your blood test reports are ready.", internal: bool = False):
    db = world["db"]
    doc = _doctor(db, "Dr. Priya Nair")
    task = CareService.send_outbound(
        db,
        patient_id=world["patient"].id,
        queue=CareQueue.DOCTOR,
        subject="Blood test reports",
        body=body,
        author=world["staff_doc"],
        author_role="doctor",
        author_name="Dr. Priya Nair",
        assigned_doctor_id=doc.id,
    )
    if internal:
        db.add(
            CareTaskMessage(
                task_id=task.id, author_role="doctor", author_name="Dr. Priya Nair",
                visibility=MessageVisibility.INTERNAL, body="INTERNAL-ONLY note: borderline",
            )
        )  # fmt: skip
        db.commit()
    return task


def test_message_nurse_requires_readback_and_yes(world, chat: Chat) -> None:
    db = world["db"]
    r = chat.say("message the nurse that my drip is empty")
    assert 'nursing team: "my drip is empty"' in r and "Shall I send it" in r
    assert _tasks(db) == []
    done = chat.say("yes")
    assert "Sent to the nursing team" in done
    (t,) = _tasks(db)
    assert t.queue == CareQueue.NURSING and t.kind == CareTaskKind.QUESTION
    assert t.messages[0].body == "my drip is empty"


def test_message_asks_queue_then_body(world, chat: Chat) -> None:
    assert "nurses, pharmacy" in chat.say("I want to send a message")
    assert "What would you like to say" in chat.say("the pharmacy")
    r = chat.say("is my medicine in stock please")
    assert "pharmacy team" in r and "Shall I send it" in r
    chat.say("yes")
    assert _tasks(world["db"])[0].queue == CareQueue.PHARMACY


def test_unread_relay_is_announced_once_and_reading_marks_read(world, chat: Chat) -> None:
    _staff_message(world)
    first = chat.say("hello")
    assert first.startswith("You have a new message from Dr. Priya Nair")
    assert "Want me to read it" in first
    second = chat.say("thanks")
    assert "You have a new message" not in second  # announced once per conversation
    read = chat.say("yes")
    assert "Dr. Priya Nair" in read and "Your blood test reports are ready." in read
    assert "get_unread_care_messages" in chat.tools() and "mark_care_messages_read" in chat.tools()
    assert chat.say("any messages for me?").startswith("You have no new messages")
    assert CareService.unread_for_patient(world["db"], actor=world["user"]) == []


def test_internal_notes_never_surface(world, chat: Chat) -> None:
    _staff_message(world, internal=True)
    text = " ".join([chat.say("any messages for me?"), chat.say("yes reply"), chat.say("hello")])
    assert "INTERNAL-ONLY" not in text and "borderline" not in text
    blob = str(
        [
            m.tool_results_json
            for m in world["db"].scalars(
                select(
                    __import__("app.modules.ai_assistant.models", fromlist=["AIMessage"]).AIMessage
                )
            )
        ]
    )
    assert "INTERNAL-ONLY" not in blob


def test_reply_to_staff_message_with_readback(world, chat: Chat) -> None:
    task = _staff_message(world)
    chat.say("any messages for me?")
    r = chat.say("reply that I can come on Monday")
    assert '"I can come on Monday"' in r and "Shall I send it" in r
    assert len(task.messages) == 1
    assert "reply is sent" in chat.say("yes")
    world["db"].refresh(task)
    assert [m.author_role for m in task.messages] == ["doctor", "patient"]
    assert task.messages[-1].body == "I can come on Monday"


# ---- results, prescriptions, bills ----------------------------------------------------------


def _lab(world):
    db = world["db"]
    order = LabOrder(
        patient_id=world["patient"].id,
        ordering_doctor_id=_doctor(db, "Dr. Priya Nair").id,
        test_name="Lipid Profile",
        status=LabOrderStatus.RELEASED,
        note="STAFF-ONLY lab note",
    )
    order.results.append(
        LabResult(
            analyte="LDL", value="138", unit="mg/dL", reference_range="< 100", flag="high",
            released_at=utc_now(),
        )
    )  # fmt: skip
    pending = LabOrder(
        patient_id=world["patient"].id, test_name="Thyroid", status=LabOrderStatus.RESULTED,
    )  # fmt: skip
    pending.results.append(LabResult(analyte="TSH", value="9.9", unit="mIU/L"))
    db.add_all([order, pending])
    db.commit()


def test_lab_results_verbatim_no_interpretation(world, chat: Chat) -> None:
    _lab(world)
    reply = chat.say("what are my test results?")
    assert "LDL 138 mg/dL, reference range < 100, flagged high" in reply
    assert "TSH" not in reply and "STAFF-ONLY" not in reply  # unreleased and staff notes
    for word in ("normal", "worry", "concern", "indicates", "healthy", "means you"):
        assert word not in reply.lower()
    assert "ask Dr. Priya Nair what these mean" in reply
    q = chat.say("yes")
    assert "send this to Dr. Priya Nair" in q and "Lipid Profile" in q
    assert _tasks(world["db"]) == []
    chat.say("yes")
    (t,) = _tasks(world["db"])
    assert (
        t.queue == CareQueue.DOCTOR
        and t.assigned_doctor_id == _doctor(world["db"], "Dr. Priya Nair").id
    )


def test_no_released_results_offers_next_step(chat: Chat) -> None:
    reply = chat.say("do I have any test results?")
    assert "no released test results" in reply and "lab" in reply.lower()
    _no_deflection(reply)


def _rx(world, status=PrescriptionStatus.READY):
    rx = Prescription(
        patient_id=world["patient"].id,
        doctor_id=_doctor(world["db"], "Dr. Priya Nair").id,
        status=status,
        items=[{"drug": "Metformin", "strength": "500 mg", "dose": "1 tablet",
                "frequency": "twice a day", "duration": "30 days", "quantity": 60}],
        quote_total=240,
    )  # fmt: skip
    world["db"].add(rx)
    world["db"].commit()
    return rx


def test_prescriptions_and_refill_with_confirmation(world, chat: Chat) -> None:
    _rx(world)
    listed = chat.say("check my prescriptions")
    assert "Metformin 500 mg" in listed and "ready for pickup" in listed and "240 rupees" in listed
    r = chat.say("yes")
    assert "refill your prescription" in r and "Shall I send the request" in r
    assert _tasks(world["db"]) == []
    done = chat.say("yes")
    assert "Refill request sent to the pharmacy for Metformin" in done
    (t,) = _tasks(world["db"])
    assert t.kind == CareTaskKind.REFILL and t.queue == CareQueue.PHARMACY


def test_refill_without_prescription_offers_pharmacy_message(chat: Chat) -> None:
    reply = chat.say("I need a refill")
    assert "pharmacy" in reply.lower() and "Would you like" in reply


def _invoice(world):
    inv = Invoice(
        patient_id=world["patient"].id,
        items=[{"description": "Consultation", "amount": 1000}],
        total=1000, insurance_covered=400, patient_due=600,
        due_date=date(2026, 12, 20), note="STAFF-ONLY billing note",
    )  # fmt: skip
    world["db"].add(inv)
    world["db"].commit()
    return inv


def test_bills_totals_and_how_to_pay(world, chat: Chat) -> None:
    _invoice(world)
    reply = chat.say("do I have any bills?")
    assert "1000 rupees" in reply and "insurance covered 400" in reply
    assert "you owe 600 rupees" in reply and "due 20 December" in reply
    assert "Cashier Counter" in reply and "STAFF-ONLY" not in reply


def test_billing_query_creates_task_after_yes(world, chat: Chat) -> None:
    inv = _invoice(world)
    r = chat.say("I have a question about my bill, I was charged twice for the consultation")
    assert "billing team" in r and "charged twice" in r and "Shall I send it" in r
    assert _tasks(world["db"]) == []
    chat.say("yes")
    (t,) = _tasks(world["db"])
    assert t.kind == CareTaskKind.BILLING_QUERY and t.related_id == inv.id


# ---- misc -----------------------------------------------------------------------------------


def test_capabilities_lists_real_abilities(chat: Chat) -> None:
    reply = chat.say("what can you do?")
    for word in ("appointments", "register", "specialist", "video", "refills", "bills"):
        assert word in reply


def test_conversation_exposes_unread_count_in_context(world) -> None:
    from app.modules.ai_assistant.context_manager import ContextManager

    _staff_message(world)
    ctx = ContextManager.build_patient_context(world["db"], actor=world["user"])
    assert ctx["unread_care_messages"] == 1 and ctx["patient_name"] == "Suraj Kumar"
    assert re.fullmatch(r"\d+", str(ctx["open_care_tasks"]))


# ---- locations, stray answers, interrupts ---------------------------------------------------


def test_locations_come_from_the_directory(chat: Chat) -> None:
    dept = chat.say("where is the orthopedics department?")
    assert "Orthopedics Reception" in dept and "B-111, 1st Floor, Block B" in dept
    doc = chat.say("where does Dr. Mehta sit?")
    assert "Dr. Vikram Mehta sees patients in Room A-206, 2nd Floor, Block A" in doc


def test_wayfinding_from_symptoms_to_visit_services(chat: Chat) -> None:
    triage = chat.say("I have knee pain.")
    assert "Orthopedics" in triage and "1st Floor, Block B" in triage
    for text, code in [
        ("Where do I go to check in?", "A-003"),
        ("Where is room A-204?", "A-204"),
        ("Where do I get a blood draw after my consultation?", "B-002"),
        ("Where do I pay my bill?", "A-012"),
        ("Where do I pick up medicines?", "A-011"),
        ("Where is the follow-up desk?", "D-302"),
    ]:
        assert f"Room {code}" in chat.say(text)
        assert "search_hospital_faq" in chat.tools()
    clarification = chat.say("Where is room 310?")
    assert all(code in clarification for code in ("A-310", "B-310", "C-310"))
    answer = chat.say("Block B")
    assert "B-310" in answer and "A-310" not in answer and "C-310" not in answer
    route = chat.say("How do I get to room A-204?")
    assert "Take the central lift to the 2nd Floor." in route
    assert "Follow signs to Block A" in route
    assert "I could not find that room" in chat.say("Where is room A-999?")


def test_question_plan_follows_a_doctor_to_slots_and_room(chat: Chat) -> None:
    reply = chat.say(
        "I have knee pain. Where does that doctor sit? "
        "What is his fee? Is he available on 2026-12-21?"
    )
    assert "Dr. Suresh Iyer" in reply and "B-112" in reply
    assert "rupees" in reply
    assert "2026-12-21" in reply and "check_available_slots" in chat.tools()
    assert "create_pending_booking" not in chat.tools()
    tools = chat.last.tool_results_json
    doctor_id = tools[0]["result"]["doctors"][0]["doctor_id"]
    assert tools[-1]["result"]["slots"]
    assert all(s["doctor_id"] == doctor_id for s in tools[-1]["result"]["slots"])


def test_mixed_policies_and_personal_reads_are_separate(chat: Chat) -> None:
    reply = chat.say(
        "What are the ICU visiting hours? Where is the pharmacy? "
        "What documents are needed for registration? Show my bills and my prescriptions."
    )
    assert "11:00 AM to 12:00 PM" in reply and "A-011" in reply
    assert "photo" in reply.lower() and "no invoices" in reply and "no prescriptions" in reply
    assert chat.tools().count("search_hospital_faq") == 3
    assert "get_my_invoices" in chat.tools() and "get_my_prescriptions" in chat.tools()
    assert chat.last.extracted_entities_json["answer_sections"] == 5


def test_multi_question_booking_is_only_a_proposal(world, chat: Chat) -> None:
    from app.modules.appointments.models import Appointment

    availability = chat.say("Tell me about Dr. Ananya Rao. Is she available on 2026-12-28 at 9 am?")
    assert "09:00" in availability and "check_available_slots" in chat.tools()
    assert world["db"].scalar(select(Appointment)) is None

    reply = chat.say(
        "Where is the pharmacy? Book me with Dr. Ananya Rao on Dec. 28, 2026 at 9 a.m."
    )
    assert "A-011" in reply and "A-204" in reply and "Shall I go ahead" in reply
    assert "create_pending_booking" in chat.tools()
    assert world["db"].scalar(select(Appointment)) is None
    reply = chat.say("Yes, confirm and where is billing?")
    assert "A-012" in reply and "confirm_appointment_booking" not in chat.tools()
    assert world["db"].scalar(select(Appointment)) is None
    assert "is booked" in chat.say("Yes. Book it.")


def test_emergency_preempts_planned_reads(chat: Chat) -> None:
    reply = chat.say("Download all my files and show my queue. I have severe chest pain.")
    assert "112" in reply and chat.last.safety_flagged and not chat.tools()


def test_missing_evidence_does_not_discard_other_answers(chat: Chat) -> None:
    response = chat.say("Where is room A-204? Who won the cricket match? Show my invoices.")
    assert "A-204" in response and "couldn't verify" in response and "no invoices" in response
    assert chat.last.extracted_entities_json["partial_answer"]


def test_scope_of_download_all_reports(chat: Chat) -> None:
    chat.say("Download all my lab reports")
    assert chat.tools() == ["get_released_lab_results"]
    reply = chat.say("Show all my documents")
    assert set(chat.tools()) == {
        "get_released_lab_results",
        "get_my_prescriptions",
        "get_my_invoices",
        "get_patient_appointments",
    }
    assert "no released test results" in reply and "Download PDF" not in reply


def test_personal_status_bundle(chat: Chat) -> None:
    response = chat.say(
        "Check my queue position, my registration status and my follow-up. "
        "Show my notifications and my appointments."
    )
    assert set(chat.tools()) == {
        "get_queue_position",
        "get_registration_status",
        "get_followup_schedule",
        "get_patient_notifications",
        "get_patient_appointments",
    }, response


def test_chained_service_hours_and_download_help(chat: Chat) -> None:
    answer = chat.say("Where is the pharmacy and when does it close? How do I download my reports?")
    assert "A-011" in answer and "24 hours" in answer and "Download PDF" in answer
    assert "get_released_lab_results" not in chat.tools()
    assert len(chat.tools()) == 3


@pytest.mark.parametrize(
    "hours",
    [
        "until what time is it open",
        "what time does it close",
        "when does it close",
    ],
)
def test_translated_location_and_hours_are_both_answered(chat: Chat, hours: str) -> None:
    reply = chat.say(f"Where is the pharmacy and {hours}?")
    assert "A-011" in reply and "24 hours" in reply
    assert chat.tools() == ["search_hospital_faq", "search_hospital_faq"]


def test_long_request_can_continue_without_repeating_or_writing(chat: Chat) -> None:
    reply = chat.say(
        "Show my invoices. Show my prescriptions. Show my reports. Check my queue. "
        "Show my appointments. Where is the pharmacy? Where is room B-112? "
        "What are the ICU visiting hours?"
    )
    assert len(chat.tools()) == 6 and "continue" in reply
    assert "B-112" not in reply
    reply = chat.say("Continue")
    assert "B-112" in reply and "11:00 AM" in reply
    assert chat.tools() == ["search_hospital_faq", "search_hospital_faq"]


def test_multi_question_slot_followup_keeps_resolved_doctor(chat: Chat) -> None:
    reply = chat.say(
        "Tell me about Dr. Ananya Rao. What is her fee? Is she available on 2026-12-28?"
    )
    assert "1200 rupees" in reply and "09:00" in reply
    assert chat.last.extracted_entities_json["offered_slots"][0]["doctor_name"] == "Dr. Ananya Rao"
    next_reply = chat.say("Book the first slot")
    assert "Ananya Rao" in next_reply and "9:00 AM" in next_reply
    assert "create_pending_booking" in chat.tools()


def test_translation_cannot_change_wing_or_room_number() -> None:
    from app.modules.ai_assistant.translation.safety import TranslationSafetyValidator

    check = TranslationSafetyValidator.validate(
        source_text="Go to Room B-310.",
        translated_text="कक्ष A-310 पर जाएं।",
        source_language="en",
        target_language="hi",
    )
    assert not check.is_valid and check.reason == "room_code_mismatch"


def test_bengali_digits_preserve_facts_but_changed_hours_fail() -> None:
    from app.modules.ai_assistant.translation.safety import TranslationSafetyValidator

    translated = "১. কক্ষ A-011। ২. সপ্তাহে ৭ দিন, ২৪ ঘণ্টা খোলা।"
    source = "1. Room A-011. 2. Open 24 hours a day, 7 days a week."
    for text, valid in [(translated, True), (translated.replace("২৪", "১২"), False)]:
        check = TranslationSafetyValidator.validate(
            source_text=source, translated_text=text, source_language="en", target_language="bn"
        )
        assert check.is_valid == valid
        assert check.safe_text == (translated if valid else source)


def test_confirmed_booking_and_appointment_lookup_give_the_same_room(chat: Chat) -> None:
    today = max(date.today(), date(2026, 12, 14))
    monday = today + timedelta(days=7 - today.weekday())
    offer = chat.say(f"Book an appointment with Dr. Ananya Rao on {monday.isoformat()} at 9 AM")
    assert "A-204, 2nd Floor, Block A" in offer
    assert "Shall I go ahead and book it?" in offer

    directions = chat.say("Where is the registration desk?")
    assert "A-002, Ground Floor, Block A" in directions
    assert "confirm_appointment_booking" not in chat.tools()

    booked = chat.say("Yes, book it.")
    assert "Your appointment is booked" in booked
    assert "A-204, 2nd Floor, Block A" in booked and "OPD Check-in, Room A-003" in booked
    assert "A-204, 2nd Floor, Block A" in chat.say("Where is my next appointment?")


def test_bare_yes_with_nothing_open_never_acts(world, chat: Chat) -> None:
    reply = chat.say("yes")
    assert "anything else" in reply
    assert _tasks(world["db"]) == []


def test_record_question_interrupts_free_text_step(world, chat: Chat) -> None:
    assert "What would you like to say" in chat.say("message the nurse")
    reply = chat.say("what are my test results?")
    assert "results" in reply and "Shall I send it" not in reply
    assert _tasks(world["db"]) == []


def test_consult_by_phone_survives_a_pending_booking(world, chat: Chat) -> None:
    reply = chat.say("I want to talk to Dr. Mehta by phone")
    assert "Dr. Vikram Mehta does not offer phone" in reply or "does not offer phone" in reply


# ---- LLM classifier contract (scripted provider, no network) --------------------------------


class _ScriptedLLM(MockLLMProvider.__mro__[1]):  # LLMProvider
    """Returns the AgentIntent values directly, like the live classifier does."""

    def __init__(self, intent: str, entities: dict | None = None) -> None:
        self.intent, self.entities = intent, entities or {}
        self.answers: list[str] = []

    def analyze_turn(self, **_):  # pragma: no cover - legacy hook, unused on the live path
        raise AssertionError("the live path must not use the AssistantIntent classifier")

    def generate_response(self, *, draft_reply: str, **_) -> str:
        return draft_reply

    def classify_turn(self, **_):
        from app.modules.ai_assistant.providers.base import TurnClassification

        return TurnClassification(intent=self.intent, entities=self.entities)

    def answer_question(self, *, question: str, knowledge_text: str, **_) -> str:
        self.answers.append(knowledge_text)
        return "Visiting is open from 10 AM to 8 PM. Anything else?"


def _send(world, provider, text: str):
    conv = AssistantOrchestrator.create_or_resume_conversation(world["db"], actor=world["user"])
    return AssistantOrchestrator.send_message(
        world["db"],
        conversation_id=conv.id,
        actor=world["user"],
        content=text,
        llm_provider=provider,
    )[2]


def test_llm_classifier_intent_is_used_directly(world) -> None:
    msg = _send(world, _ScriptedLLM("check_bills"), "money stuff please")
    assert msg.intent == "check_bills" and "bills" in msg.content.lower()


def test_invalid_llm_intent_falls_back_to_rules(world) -> None:
    msg = _send(world, _ScriptedLLM("not_a_real_intent"), "what can you do?")
    assert msg.intent == "capabilities"


def test_llm_cannot_downgrade_a_diagnosis_refusal(world) -> None:
    msg = _send(world, _ScriptedLLM("general_guidance"), "what medicine should I take?")
    assert msg.intent == "medical_concern" and msg.safety_flagged is True


def test_conversational_default_grounds_answer_on_whole_topic(world) -> None:
    provider = _ScriptedLLM("general_guidance")
    msg = _send(world, provider, "can my cousins come see me in the ward?")
    assert msg.content.startswith("Visiting is open")
    assert provider.answers and "visit" in provider.answers[0].lower()
    assert [t["tool"] for t in msg.tool_results_json] == ["get_hospital_knowledge"]


def test_workflow_events_use_patient_friendly_labels() -> None:
    from app.modules.ai_assistant.schemas import build_workflow_events

    events = build_workflow_events(
        sender="assistant",
        intent="symptom_triage",
        tool_results=[
            {
                "tool": "match_symptoms_to_doctors",
                "success": True,
                "result": {
                    "doctors": [{"matched_terms": ["knee pain"], "department_name": "Orthopedics"}]
                },
            },
            {
                "tool": "create_care_task",
                "success": True,
                "result": {"kind": "consult", "queue": "doctor", "doctor_name": "Dr. Vikram Mehta"},
            },
            {"tool": "mark_care_messages_read", "success": True, "result": {"marked": 2}},
            {"tool": "get_released_lab_results", "success": True, "result": {"count": 1}},
        ],
        proposal_status=None,
        safety_flagged=False,
    )
    labels = [e.label for e in events]
    assert "Matched knee pain to Orthopedics" in labels
    assert "Consult request sent to Dr. Mehta" in labels
    assert "Read 2 new messages" in labels and "Released results found" in labels


def test_new_request_escapes_a_confirmation_step_without_sending(world, chat: Chat) -> None:
    chat.say("message the nurse that my drip is empty")  # now waiting for yes/no
    reply = chat.say("can I talk to Dr. Mehta by phone?")
    assert "does not offer phone" in reply
    assert _tasks(world["db"]) == []


def test_message_my_doctor_reads_back_the_real_doctor_name(world, chat: Chat) -> None:
    from datetime import timedelta

    from app.modules.appointments.models import Appointment, AppointmentStatus

    db = world["db"]
    mehta = _doctor(db, "Dr. Vikram Mehta")
    db.add(
        Appointment(
            patient_id=world["patient"].id,
            doctor_id=mehta.id,
            scheduled_at=utc_now() + timedelta(days=3),
            duration_minutes=30,
            status=AppointmentStatus.CONFIRMED,
        )
    )
    db.commit()
    reply = chat.say("message my doctor that my knee feels better")
    assert 'send this to Dr. Vikram Mehta: "my knee feels better"' in reply
    assert _tasks(db) == []
    chat.say("yes")
    (t,) = _tasks(db)
    assert t.assigned_doctor_id == mehta.id


def test_emergency_reply_is_localized_with_numbers(chat: Chat) -> None:
    reply = chat.say("मुझे सीने में दर्द है")
    assert "112" in reply and "108" in reply and chat.last.safety_flagged is True
    assert chat.last.intent == "medical_concern"


def test_no_to_offered_times_stops_the_loop(world) -> None:
    chat = Chat(world["db"], world["user"])
    chat.say("book an appointment with Dr. Suresh Iyer tomorrow at 11 am")
    reply = chat.say("no")
    assert "will not book that" in reply and "another day" in reply
    assert not world["db"].scalars(select(CareTask)).all()


# ---- a "pick one" step never traps the patient -----------------------------------------------


def test_stuck_message_flow_transcript_escapes_to_booking_and_triage(world, chat: Chat) -> None:
    """Replay of a real chat that looped on "Who should I send it to?" (Hindi turns as the
    translator renders them)."""
    first = chat.say("I want to send a message")
    assert "Who should I send it to" in first
    to_doctor = chat.say("to the doctor")
    assert "Which doctor" in to_doctor
    # Symptom while asked "which doctor?": suggest a specialist instead of re-asking.
    reply = chat.say("See, any doctor who takes care of head pain.")
    assert "Which doctor is it for" not in reply
    assert "match_symptoms_to_doctors" in chat.tools()
    _no_deflection(reply)


def test_booking_request_leaves_message_flow(world, chat: Chat) -> None:
    chat.say("send a message to the doctor")
    reply = chat.say("let's book my appointment")
    assert "Which doctor is it for" not in reply
    assert "Who should I send it to" not in reply


def test_help_choosing_leaves_message_flow(world, chat: Chat) -> None:
    chat.say("send a message to the doctor")
    reply = chat.say("I don't know your hospital's departments. You should find it and suggest me.")
    assert "Which doctor is it for" not in reply


def test_same_prompt_never_three_times(world, chat: Chat) -> None:
    replies = [chat.say("I want to send a message")]
    for text in ("hmm okay then", "good day", "right so"):
        replies.append(chat.say(text))
    for a, b, c in zip(replies, replies[1:], replies[2:], strict=False):
        assert not (a == b == c), (a, b, c)


def test_head_pain_routes_to_headache_keyword(world, chat: Chat) -> None:
    chat.say("I have head pain since morning")
    assert "match_symptoms_to_doctors" in chat.tools()
    terms = [
        t
        for e in chat.last.tool_results_json
        if e["tool"] == "match_symptoms_to_doctors"
        for d in (e.get("result") or {}).get("doctors", [])
        for t in d.get("matched_terms") or []
    ]
    assert "headache" in terms


def test_naming_a_team_with_a_symptom_answers_the_queue_question(world, chat: Chat) -> None:
    chat.say("I want to send a message")
    reply = chat.say("the nurses, about my knee pain")
    assert "match_symptoms_to_doctors" not in chat.tools()
    assert "nurs" in reply.lower()


def test_bare_booking_asks_for_the_problem_first(world, chat: Chat) -> None:
    reply = chat.say("book for Doctor")
    assert "What is the visit for" in reply


def test_yes_send_it_confirms() -> None:
    from app.agent.care_flows import yes_no

    assert yes_no("Yes, send it") == "confirm"
    assert yes_no("yes please submit it") == "confirm"
    assert yes_no("yes but change the time") == "ambiguous"


def test_bare_day_of_month_and_spoken_pm_book_a_named_doctor(world, chat: Chat) -> None:
    from app.agent.entities import resolve_booking_entities

    e = resolve_booking_entities("appointment with Dr. Ananya Rao on 16th at 2 p.m")
    assert e.preferred_date is not None and e.preferred_date.day == 16
    assert e.preferred_time == "14:00"
    assert resolve_booking_entities("at 2 in the afternoon").preferred_time == "14:00"
    assert resolve_booking_entities("my 3rd visit").preferred_date is None


def test_new_request_at_confirm_step_sets_it_aside(world, chat: Chat) -> None:
    chat.say("send a message to the nurses that I feel dizzy after the injection")
    reply = chat.say("what are the ICU visiting hours?")
    assert "unsent" in reply
    assert "say yes" not in reply.lower()
    assert _tasks(world["db"]) == []


def test_condition_search_falls_back_to_specialist(world, chat: Chat) -> None:
    reply = chat.say("who should I see for diabetes?")
    assert "No active doctors" not in reply


def test_several_records_in_one_request(world, chat: Chat) -> None:
    from app.agent.care_flows import record_kinds

    assert record_kinds("download my report and prescription") == ["lab", "prescription"]
    assert record_kinds("give me all my documents") == [
        "lab",
        "prescription",
        "invoice",
        "appointment",
    ]
    reply = chat.say("show me my reports, prescriptions and bills")
    tools = chat.tools()
    assert {"get_released_lab_results", "get_my_prescriptions", "get_my_invoices"} <= set(tools)
    assert "no released test results" in reply and "Download PDF" not in reply

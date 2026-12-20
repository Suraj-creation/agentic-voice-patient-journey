"""Ground spoken directions in the same SQL room directory as the hospital map."""

import re
from collections import defaultdict
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.appointments.models import Appointment, AppointmentStatus
from app.modules.departments.models import Department
from app.modules.doctors.models import Doctor
from app.modules.navigation.service import (
    FLOORS,
    LOCATION_CUE,
    destination,
    directions,
    doctor_locations,
    doctors_by_room,
    list_rooms,
    match_rooms,
    normalize,
    room_location,
    room_reference,
)
from app.modules.visits.models import Visit, VisitStatus

_NEXT_STAGE = re.compile(r"\bwhere (?:do|should|can) (?:i|we) go next\b", re.I)
_BLOCK_ONLY = re.compile(r"^(?:in )?(?:block|wing)\s+([a-d])(?: please)?[.!? ]*$", re.I)
_ROUTE_CUE = re.compile(r"\b(?:directions|how (?:do|can) i (?:get to|reach))\b", re.I)
_MY_APPOINTMENT = re.compile(
    r"\b(?:where (?:is|(?:do|should) i go for)|(?:which|what) (?:room|floor|block) (?:is|for)) "
    r"(?:my|the) (?:next |upcoming )?(?:appointment|consultation)\b",
    re.I,
)
_EXPLICIT_DIRECTION = re.compile(
    r"\b(where (?:is|are|do|does|should|can|will)|which (?:floor|room|block)|"
    r"what (?:floor|room|is on)|what's on|directions to|how (?:do|can) i (?:get to|reach|find))\b",
    re.I,
)
_FLOOR_LIST = re.compile(
    r"\b(?:how many|list|show|what|which|all|tell me about)\b.{0,40}\bfloors\b", re.I
)
_ORDINALS = ("ground", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")
_FLOOR_NAMES = {
    level: {
        label.lower(),
        f"floor {level}",
        *([f"{_ORDINALS[level]} floor"] if 0 <= level < len(_ORDINALS) else []),
    }
    for level, label in FLOORS.items()
}


def requested_floor(text: str) -> int | None:
    normalized = f" {normalize(text)} "
    return next(
        (
            level
            for level, names in _FLOOR_NAMES.items()
            if any(f" {name} " in normalized for name in names)
        ),
        None,
    )


_STAGE_DESTINATIONS = {
    "ENQUIRY": "A-001",
    "APPOINTMENT": "A-003",
    "REGISTRATION": "A-003",
    "DISCHARGE": "D-302",
    "FOLLOW_UP": "D-302",
}


def has_location_cue(question: str) -> bool:
    return bool(LOCATION_CUE.search(question))


def is_navigation_request(question: str) -> bool:
    return bool(
        room_reference(question)
        or _EXPLICIT_DIRECTION.search(question)
        or _NEXT_STAGE.search(question)
        or _FLOOR_LIST.search(question)
        or requested_floor(question) is not None
    )


def room_block_followup(question: str, previous_question: str) -> str:
    block = _BLOCK_ONLY.fullmatch(question.strip())
    previous = room_reference(previous_question)
    if block and previous and previous[0] is None:
        return f"Where is Room {block[1].upper()}-{previous[1]}?"
    if re.search(r"\b(?:who|what|which)\b.*\b(?:there|that floor)\b", question, re.I):
        floor = requested_floor(previous_question)
        if floor is not None:
            return re.sub(
                r"\b(?:there|that floor)\b", f"on the {FLOORS[floor]}", question, flags=re.I
            )
    return question


def stage_directions(db: Session, stage: str | None) -> str:
    code = _STAGE_DESTINATIONS.get(stage, "A-001")
    location = destination(db, code)
    return f" Go to {location}." if location else ""


def _appointment_reply(db: Session, patient_id: UUID) -> str | None:
    stmt = select(Appointment).where(
        Appointment.patient_id == patient_id,
        Appointment.status.in_([AppointmentStatus.CONFIRMED, AppointmentStatus.PENDING]),
    )
    now = datetime.now(timezone.utc)
    appt = db.scalar(stmt.where(Appointment.scheduled_at >= now).order_by(Appointment.scheduled_at))
    if appt is None:
        return None
    doctor = db.get(Doctor, appt.doctor_id)
    location = doctor_locations(db, [doctor]).get(doctor.id) if doctor else None
    if location:
        return f"For your appointment with {doctor.full_name}, go to {location}."
    return "Your appointment location is unavailable. Please confirm it with the front desk."


def location_reply(
    db: Session, question: str, *, patient_id: UUID | None = None, stage: str | None = None
) -> str | None:
    """Resolve room numbers, named clinicians, services or the patient's next stop."""
    if not (has_location_cue(question) or is_navigation_request(question)):
        return None
    rooms = list_rooms(db)
    floor = requested_floor(question)
    if floor is not None and not room_reference(question):
        floor_rooms = [room for room in rooms if room.floor == floor]
        if floor_rooms:
            consultants = doctors_by_room(db, floor_rooms)
            departments = dict(db.execute(select(Department.id, Department.name)).all())
            doctors_only = bool(
                re.search(r"\b(?:doctors?|consultants?|specialists?)\b", question, re.I)
            )
            if doctors_only:
                names = [
                    f"{d.full_name} ({room.code})"
                    for room in floor_rooms
                    for d in consultants.get(room.code, [])
                ]
                return (
                    f"Doctors listed on the {FLOORS[floor]}:\n"
                    + "\n".join(f"• {name}" for name in names)
                    if names
                    else f"The directory has no consulting doctors on the {FLOORS[floor]}."
                )
            blocks: dict[str, list[str]] = defaultdict(list)
            for room in floor_rooms:
                if room.category != "consultation":
                    name = (
                        departments.get(room.department_id, room.name)
                        if room.department_entry
                        else room.name
                    )
                    blocks[room.block].append(f"{name} ({room.code})")
            return f"On the {FLOORS[floor]}:\n" + "\n".join(
                f"• Block {block} — {', '.join(entries)}"
                for block, entries in sorted(blocks.items())
            )
    if _FLOOR_LIST.search(question):
        departments = dict(db.execute(select(Department.id, Department.name)).all())
        levels: dict[int, dict[str, None]] = defaultdict(dict)
        for room in rooms:
            name = departments.get(room.department_id) or room.name
            levels[room.floor][name] = None
        if levels:
            return f"The directory covers {len(levels)} levels:\n" + "\n".join(
                f"• {FLOORS[level]} — {', '.join(names)}" for level, names in sorted(levels.items())
            )
    matches = match_rooms(question, rooms)
    if room_reference(question):
        if not matches and rooms:
            return "I could not find that room in the hospital map. Please check the room number."
        if len(matches) > 1:
            options = " or ".join(f"{room.code} ({room.name})" for room in matches)
            return f"That room number appears in more than one block. Did you mean {options}?"

    if len(matches) == 1 and room_reference(question):
        room = matches[0]
        doctors = doctors_by_room(db, [room]).get(room.code, [])
        clinicians = ""
        if doctors:
            clinicians = " Consultations here: " + ", ".join(d.full_name for d in doctors) + "."
        reply = f"{room.name} is in {room_location(room)}. {room.purpose}{clinicians}"
        if _ROUTE_CUE.search(question):
            steps = "\n".join(f"{i}. {step}" for i, step in enumerate(directions(room), start=1))
            reply += f"\n\n{steps}"
        return reply

    text = f" {normalize(question)} "
    doctors = list(db.scalars(select(Doctor).where(Doctor.is_active)).all())
    full_names = [d for d in doctors if f" {normalize(d.full_name).removeprefix('dr ')} " in text]
    named = full_names or [
        d
        for d in doctors
        if any(
            f" {prefix} {part} " in text
            for prefix in ("dr", "doctor")
            for part in {
                normalize(d.full_name).removeprefix("dr ").split()[0],
                normalize(d.full_name).split()[-1],
            }
        )
    ]
    if len(named) == 1:
        doctor = named[0]
        if location := doctor_locations(db, named, rooms).get(doctor.id):
            return f"{doctor.full_name} sees patients in {location}."
    if len(named) > 1:
        names = ", ".join(d.full_name for d in named)
        return f"Which doctor do you mean: {names}?"

    if patient_id and _MY_APPOINTMENT.search(question):
        if answer := _appointment_reply(db, patient_id):
            return answer
        return "I could not find an upcoming appointment with a location. Check your Appointments."

    if len(matches) == 1:
        room = matches[0]
        path = " ".join(directions(room)[1:-1])
        return f"For {room.name}, go to {room_location(room)}. {room.purpose} {path}".strip()
    if len(matches) > 1:
        options = " or ".join(f"{room.name} ({room_location(room)})" for room in matches)
        return f"Which destination do you need: {options}?"

    next_stop = bool(_NEXT_STAGE.search(question))
    if next_stop:
        if stage == "VISIT":
            if patient_id:
                visit = db.scalar(
                    select(Visit)
                    .where(
                        Visit.patient_id == patient_id,
                        Visit.status.in_(
                            [
                                VisitStatus.CHECKED_IN,
                                VisitStatus.WAITING,
                                VisitStatus.IN_CONSULTATION,
                            ]
                        ),
                    )
                    .order_by(Visit.check_in_at.desc())
                )
                doctor = db.get(Doctor, visit.doctor_id) if visit and visit.doctor_id else None
                if doctor and (location := doctor_locations(db, [doctor], rooms).get(doctor.id)):
                    return (
                        f"When your queue number is called, go to {location} "
                        f"for {doctor.full_name}."
                    )
            desk = destination(db, "A-003")
            if desk:
                return f"Check your queue ticket and confirm your consultation room at {desk}."
        next_step = stage_directions(db, stage).strip()
        return next_step or None

    # Continue to support departments added to the directory independently of the demo map.
    for dept in db.scalars(select(Department).where(Department.is_active)).all():
        if f" {normalize(dept.name)} " in text and dept.floor_location:
            entry = next(
                (room for room in rooms if room.department_id == dept.id and room.department_entry),
                None,
            )
            if entry:
                return f"{dept.name} reception is in {room_location(entry)}."
            return f"The {dept.name} department is on {dept.floor_location}."
    return None

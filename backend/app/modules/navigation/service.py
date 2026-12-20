import re
from collections import defaultdict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.departments.models import Department
from app.modules.doctors.models import Doctor
from app.modules.navigation.models import HospitalRoom

FLOORS = {
    -2: "Basement B2",
    -1: "Basement B1",
    0: "Ground Floor",
    1: "1st Floor",
    2: "2nd Floor",
    3: "3rd Floor",
    4: "4th Floor",
    5: "5th Floor",
    6: "6th Floor",
    7: "7th Floor",
    8: "8th Floor",
}
BLOCKS = {"A": "northwest", "B": "northeast", "C": "southwest", "D": "southeast"}
ROOM_SOURCE_PREFIX = "hospital-rooms/"
LOCATION_CUE = re.compile(
    r"\b(where|located|location|which (floor|block|room)|what floor|"
    r"how (?:do|can) i (?:get (?:to|there)|reach|find)|"
    r"find the|directions?|room|sits?|sit)\b",
    re.I,
)

# Wing letters distinguish, for example, Dermatology A-310 from Neurology B-310.
_CODE = re.compile(r"\b([a-d])[-\s]+(b?\d{3}|b\d{2})\b", re.I)
_NUMBER = re.compile(r"\b(?:room\s+(?:number\s+)?|^)(b?\d{3}|b\d{2})\b", re.I)
_BLOCK = re.compile(r"\b(?:block|wing)\s+([a-d])\b", re.I)


def room_reference(text: str) -> tuple[str | None, str] | None:
    if match := _CODE.search(text):
        return match[1].upper(), match[2].upper()
    if match := _NUMBER.search(text):
        block = _BLOCK.search(text)
        return block[1].upper() if block else None, match[1].upper()
    return None


def room_location(room: HospitalRoom) -> str:
    return f"Room {room.code}, {FLOORS[room.floor]}, Block {room.block}"


def directions(room: HospitalRoom) -> list[str]:
    if room.code == "A-004":
        return [
            "Use the signed Emergency entrance on the Ground Floor of Block A.",
            "Report to the Emergency team at Room A-004.",
        ]
    steps = ["Enter through the Main Entrance into the Ground Floor concourse."]
    if room.floor != 0:
        steps.append(f"Take the central lift to the {FLOORS[room.floor]}.")
    steps.append(f"Follow signs to Block {room.block} ({BLOCKS[room.block]} wing).")
    steps.append(f"Find Room {room.code} for {room.name}.")
    return steps


def list_rooms(db: Session) -> list[HospitalRoom]:
    return list(db.scalars(select(HospitalRoom).order_by(HospitalRoom.floor, HospitalRoom.code)))


def doctor_room_code(doctor: Doctor) -> str | None:
    reference = room_reference(doctor.room or "")
    if reference:
        block, number = reference
        if block:
            return f"{block}-{number}"
    return None


def doctor_locations(
    db: Session, doctors: list[Doctor], rooms: list[HospitalRoom] | None = None
) -> dict[UUID, str]:
    if not doctors:
        return {}
    entries = list_rooms(db) if rooms is None else rooms
    by_code = {room.code: room for room in entries}
    primary = {room.department_id: room for room in entries if room.department_entry}
    locations = {}
    for doctor in doctors:
        room = by_code.get(doctor_room_code(doctor))
        if room and room.department_id == doctor.department_id:
            locations[doctor.id] = room_location(room)
        elif doctor.room:
            # Keep an independently edited room label. Its floor may differ from the department.
            locations[doctor.id] = doctor.room
        elif entry := primary.get(doctor.department_id):
            locations[doctor.id] = f"{entry.name}, {room_location(entry)}"
    return locations


def doctors_by_room(db: Session, rooms: list[HospitalRoom]) -> dict[str, list[Doctor]]:
    room_departments = {room.code: room.department_id for room in rooms}
    result: dict[str, list[Doctor]] = defaultdict(list)
    doctors = db.scalars(select(Doctor).where(Doctor.is_active).order_by(Doctor.full_name))
    for doctor in doctors:
        if doctor.consultation_modes and "in_person" not in doctor.consultation_modes:
            continue
        code = doctor_room_code(doctor)
        if code is not None and room_departments.get(code) == doctor.department_id:
            result[code].append(doctor)
    return result


def appointment_directions(db: Session, doctor_id: UUID | str | None) -> str:
    if not doctor_id:
        return ""
    doctor = db.get(Doctor, UUID(str(doctor_id)))
    if doctor is None:
        return ""
    location = doctor_locations(db, [doctor]).get(doctor.id)
    if not location:
        return ""
    return f" For an in-person appointment, go to {location}."


def destination(db: Session, code: str) -> str | None:
    room = db.get(HospitalRoom, code)
    return f"{room.name}, {room_location(room)}" if room else None


def normalize(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def match_rooms(question: str, rooms: list[HospitalRoom]) -> list[HospitalRoom]:
    if reference := room_reference(question):
        block, number = reference
        return [
            room
            for room in rooms
            if room.code.split("-")[1] == number and (block is None or room.block == block)
        ]

    text = f" {normalize(question)} "
    matches = []
    for room in rooms:
        for phrase in {room.name, *room.aliases}:
            normalized = normalize(phrase)
            if f" {normalized} " in text:
                matches.append((len(normalized.split()), room))
    if not matches:
        return []
    longest = max(length for length, _ in matches)
    return list({room.code: room for length, room in matches if length == longest}.values())


def room_document_text(
    room: HospitalRoom, department: Department | None, doctors: list[Doctor]
) -> str:
    lines = [f"{room.name} is at {room_location(room)}.", room.purpose]
    if department:
        lines.append(f"Department: {department.name}.")
    if doctors:
        names = ", ".join(doc.full_name for doc in doctors)
        lines.append(f"In-person consultations: {names}.")
    if room.aliases:
        lines.append("Also known as: " + ", ".join(room.aliases) + ".")
    lines.extend(directions(room))
    return "\n".join(lines)

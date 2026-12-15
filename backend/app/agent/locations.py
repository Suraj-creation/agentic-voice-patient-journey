"""Where departments and doctors are, answered from the directory tables (not the KB text)."""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.departments.models import Department
from app.modules.doctors.models import Doctor

_LOCATION_CUE = re.compile(
    r"\b(where|located|location|which (floor|block)|what floor|how (do|can) i (get|reach)|"
    r"find the|directions?|room|sits?|sit)\b",
    re.IGNORECASE,
)
_GENERIC_STEMS = {"medic", "gener", "and"}


def _stems(name: str) -> set[str]:
    words = re.findall(r"[A-Za-z]+", name.lower())
    return {w[:5] for w in words if len(w) >= 4 and w[:5] not in _GENERIC_STEMS}


def has_location_cue(question: str) -> bool:
    return bool(_LOCATION_CUE.search(question))


def location_reply(db: Session, question: str) -> str | None:
    """A spoken location answer for 'where is Cardiology / Dr. Mehta', or None."""
    if not _LOCATION_CUE.search(question):
        return None
    low = question.lower()
    words = re.findall(r"[a-z]+", low)
    prefixes = {w[:5] for w in words if len(w) >= 4}

    doctors = db.scalars(select(Doctor).where(Doctor.is_active.is_(True))).all()
    named = [
        d
        for d in doctors
        if any(
            t in words for t in re.findall(r"[a-z]{4,}", d.full_name.lower()) if t not in {"doctor"}
        )
    ]
    if len(named) == 1 and named[0].room:
        d = named[0]
        dept = db.get(Department, d.department_id)
        where = f" in the {dept.name} department, {dept.floor_location}" if dept else ""
        return f"{d.full_name} sees patients in {d.room}{where}."

    for dept in db.scalars(select(Department).where(Department.is_active.is_(True))).all():
        hit = bool(_stems(dept.name) & prefixes) or (dept.name.lower() == "ent" and "ent" in words)
        if hit and dept.floor_location:
            rooms = [d for d in doctors if d.department_id == dept.id and d.room]
            extra = (
                " " + " and ".join(f"{d.full_name} is in {d.room}" for d in rooms[:3]) + "."
                if rooms
                else ""
            )
            return f"The {dept.name} department is on {dept.floor_location}.{extra}"
    return None

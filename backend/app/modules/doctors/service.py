import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.modules.departments.models import Department
from app.modules.doctors.models import Doctor, DoctorAvailability
from app.modules.doctors.schemas import DoctorAvailabilityCreate, DoctorCreate

# Words too common in symptom phrases to count alone ("chest pain" must not match "knee pain").
_GENERIC = frozenset(
    "i a an the my me have has had is am are in on of to and or with for since from "
    "pain problem problems issue issues symptom symptoms trouble feeling feel doctor "
    "very bad severe mild some any high low blood".split()
)


_PAIN_WORDS = frozenset({"ache", "hurt", "hurting", "aching"})


# Everyday phrasings mapped onto the stored keyword ("head pain" would otherwise match every
# "<part> pain" keyword equally).
_SYMPTOM_SYNONYM_RE = re.compile(
    r"\b(head ?pain|pain in (?:my |the )?head|head (?:is )?(?:hurting|aching)|head hurts)\b",
    re.IGNORECASE,
)
_PAIN_LOCATION_RE = re.compile(
    r"\b(?:pain|ache) in (?:my |the |both |one |left |right )*"
    r"(neck|legs?|knees?|shoulders?|back|hips?|ankles?|wrists?)\b",
    re.I,
)


def _tokens(text: str) -> list[str]:
    """Lower-case word tokens: trailing plural 's' stripped, ache/hurt read as 'pain'.

    The same rule is applied to patient text and to stored terms.
    """
    out = []
    for t in re.findall(r"[a-z0-9]+", text.lower()):
        if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
            t = t[:-1]
        out.append("pain" if t in _PAIN_WORDS else t)
    return out


def _contains(haystack: list[str], needle: list[str]) -> bool:
    n = len(needle)
    return n > 0 and any(haystack[i : i + n] == needle for i in range(len(haystack) - n + 1))


def _score_terms(text_tokens: list[str], terms: list[str]) -> tuple[int, list[str]]:
    """Whole-phrase match scores 3 + words; a distinctive shared word scores 1."""
    text_set = set(text_tokens)
    score, matched = 0, []
    for term in terms:
        toks = _tokens(term)
        if not toks:
            continue
        if _contains(text_tokens, toks):
            score += 3 + len(toks)
            matched.append(term)
        elif ("pain" not in text_set or "pain" in toks) and any(
            t in text_set for t in toks if t not in _GENERIC
        ):
            score += 1
            matched.append(term)
    return score, matched


class DoctorService:
    """Domain service for doctors and weekly availability windows."""

    @staticmethod
    def create_doctor(db: Session, *, payload: DoctorCreate, commit: bool = True) -> Doctor:
        if db.get(Department, payload.department_id) is None:
            raise NotFoundError("Department not found.")
        code = payload.doctor_code.strip().upper()
        if db.scalar(select(Doctor).where(Doctor.doctor_code == code)) is not None:
            raise ConflictError("Doctor code already exists.")

        doctor = Doctor(
            doctor_code=code,
            user_id=payload.user_id,
            department_id=payload.department_id,
            full_name=payload.full_name.strip(),
            specialisation=payload.specialisation.strip(),
            is_active=payload.is_active,
            qualifications=payload.qualifications,
            bio=payload.bio,
            years_experience=payload.years_experience,
            languages=payload.languages,
            conditions_treated=[c.strip().lower() for c in payload.conditions_treated],
            consultation_modes=payload.consultation_modes,
            consultation_fee=payload.consultation_fee,
            room=payload.room,
        )
        db.add(doctor)
        if commit:
            db.commit()
            db.refresh(doctor)
        else:
            db.flush()
        return doctor

    @staticmethod
    def list_doctors(
        db: Session,
        *,
        department_id: UUID | None = None,
        specialisation: str | None = None,
        active_only: bool = True,
    ) -> list[Doctor]:
        stmt = select(Doctor)
        if active_only:
            stmt = stmt.where(Doctor.is_active.is_(True))
        if department_id is not None:
            stmt = stmt.where(Doctor.department_id == department_id)
        if specialisation and specialisation.strip():
            stmt = stmt.where(Doctor.specialisation.ilike(f"%{specialisation.strip()}%"))
        return list(db.scalars(stmt.order_by(Doctor.full_name.asc())).all())

    @staticmethod
    def get_doctor(db: Session, *, doctor_id: UUID) -> Doctor:
        doctor = db.get(Doctor, doctor_id)
        if doctor is None:
            raise NotFoundError("Doctor not found.")
        return doctor

    @staticmethod
    def list_availability(
        db: Session, *, doctor_id: UUID, day_of_week: int | None = None
    ) -> list[DoctorAvailability]:
        DoctorService.get_doctor(db, doctor_id=doctor_id)
        stmt = select(DoctorAvailability).where(
            DoctorAvailability.doctor_id == doctor_id,
            DoctorAvailability.is_available.is_(True),
        )
        if day_of_week is not None:
            stmt = stmt.where(DoctorAvailability.day_of_week == day_of_week)
        return list(
            db.scalars(
                stmt.order_by(
                    DoctorAvailability.day_of_week.asc(),
                    DoctorAvailability.start_time.asc(),
                )
            ).all()
        )

    @staticmethod
    def add_availability(
        db: Session, *, doctor_id: UUID, payload: DoctorAvailabilityCreate
    ) -> DoctorAvailability:
        DoctorService.get_doctor(db, doctor_id=doctor_id)
        existing = db.scalar(
            select(DoctorAvailability).where(
                DoctorAvailability.doctor_id == doctor_id,
                DoctorAvailability.day_of_week == payload.day_of_week,
                DoctorAvailability.start_time == payload.start_time,
                DoctorAvailability.end_time == payload.end_time,
            )
        )
        if existing is not None:
            raise ConflictError("This availability window already exists for the doctor.")

        window = DoctorAvailability(
            doctor_id=doctor_id,
            day_of_week=payload.day_of_week,
            start_time=payload.start_time,
            end_time=payload.end_time,
            slot_duration_minutes=payload.slot_duration_minutes,
            is_available=payload.is_available,
        )
        db.add(window)
        db.commit()
        db.refresh(window)
        return window

    @staticmethod
    def find_for_symptoms(
        db: Session, *, text: str, limit: int = 3
    ) -> list[tuple[Doctor, Department, list[str]]]:
        """Rank active doctors in active OPD departments by overlap between the patient's
        words and the doctor's conditions_treated / the department's symptom_keywords.

        Keyword matching only: it routes to a speciality, it never infers a diagnosis.
        """
        text_tokens = _tokens(
            _PAIN_LOCATION_RE.sub(r"\1 pain", _SYMPTOM_SYNONYM_RE.sub("headache", text))
        )
        if not text_tokens:
            return []
        rows = db.execute(
            select(Doctor, Department)
            .join(Department, Doctor.department_id == Department.id)
            .where(
                Doctor.is_active.is_(True),
                Department.is_active.is_(True),
                Department.is_opd.is_(True),
            )
        ).all()
        ranked: list[tuple[int, int, str, Doctor, Department, list[str]]] = []
        for doctor, dept in rows:
            d_score, d_terms = _score_terms(text_tokens, list(doctor.conditions_treated or []))
            k_score, k_terms = _score_terms(text_tokens, list(dept.symptom_keywords or []))
            if d_score + k_score == 0:
                continue
            matched = list(dict.fromkeys(d_terms + k_terms))
            ranked.append(
                (
                    2 * d_score + k_score,
                    doctor.years_experience or 0,
                    doctor.full_name,
                    doctor,
                    dept,
                    matched,
                )
            )
        ranked.sort(key=lambda r: (-r[0], -r[1], r[2]))
        return [(d, dept, m) for _, _, _, d, dept, m in ranked[: max(limit, 0)]]

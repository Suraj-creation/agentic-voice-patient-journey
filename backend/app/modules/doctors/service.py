from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.modules.departments.models import Department
from app.modules.doctors.models import Doctor, DoctorAvailability
from app.modules.doctors.schemas import DoctorAvailabilityCreate, DoctorCreate


class DoctorService:
    """Domain service for doctors and weekly availability windows."""

    @staticmethod
    def create_doctor(db: Session, *, payload: DoctorCreate) -> Doctor:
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
        )
        db.add(doctor)
        db.commit()
        db.refresh(doctor)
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

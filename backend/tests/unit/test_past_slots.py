"""Slots and bookings in the past (relative to the service clock) are not offered/accepted."""

from datetime import date, datetime, time, timezone

import pytest
from sqlalchemy.orm import Session

from app.core.exceptions import ValidationDomainError
from app.modules.appointments.schemas import AppointmentCreate
from app.modules.appointments.service import AppointmentService
from app.modules.departments.schemas import DepartmentCreate
from app.modules.departments.service import DepartmentService
from app.modules.doctors.schemas import DoctorAvailabilityCreate, DoctorCreate
from app.modules.doctors.service import DoctorService
from tests.unit.test_phase10_booking_safety import _user

NOW = datetime(2026, 12, 15, 15, 30, tzinfo=timezone.utc)  # 21:00 IST, Tuesday


def test_past_slots_hidden_and_past_booking_rejected(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.modules.appointments.service._utcnow", lambda: NOW)
    dept = DepartmentService.create_department(
        db_session, payload=DepartmentCreate(code="CARD", name="Cardiology")
    )
    doc = DoctorService.create_doctor(
        db_session,
        payload=DoctorCreate(
            doctor_code="DOC-P1",
            department_id=dept.id,
            full_name="Dr. Past",
            specialisation="Cardiology",
        ),
    )
    for dow in (1, 2):  # Tue, Wed 09:00-17:00 IST
        DoctorService.add_availability(
            db_session,
            doctor_id=doc.id,
            payload=DoctorAvailabilityCreate(
                doctor_id=doc.id,
                day_of_week=dow,
                start_time=time(9, 0),
                end_time=time(17, 0),
                slot_duration_minutes=30,
            ),
        )
    alice = _user(db_session, "past@example.com", "Alice Past")

    assert not AppointmentService.get_available_slots(
        db_session, target_date=date(2026, 12, 15), doctor_id=doc.id
    )
    with pytest.raises(ValidationDomainError, match="already passed"):
        AppointmentService.book_appointment(
            db_session,
            actor=alice,
            payload=AppointmentCreate(
                doctor_id=doc.id,
                scheduled_at=datetime(2026, 12, 15, 8, 30, tzinfo=timezone.utc),
            ),
        )
    assert AppointmentService.get_available_slots(
        db_session, target_date=date(2026, 12, 16), doctor_id=doc.id
    )

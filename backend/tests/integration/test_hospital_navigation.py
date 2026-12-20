from datetime import date, datetime

from sqlalchemy import select

from app.modules.appointments.models import Appointment, AppointmentStatus
from app.modules.doctors.models import Doctor
from app.modules.navigation.service import FLOORS, list_rooms
from app.modules.patients.models import Patient
from app.modules.rag.ingestion import KnowledgeIngestionService
from app.modules.rag.models import KnowledgeChunk, KnowledgeDocument
from app.modules.rag.retriever import RAGRetriever
from app.scripts import seed_directory


def test_every_room_maps_and_retrieves_from_its_own_embedded_source(client, db_session):
    counts = seed_directory.seed(db_session)
    report = KnowledgeIngestionService.ensure_seeded(db_session)
    assert report and report.documents_ingested >= counts["rooms"]
    assert KnowledgeIngestionService.ensure_seeded(db_session) is None

    response = client.get("/api/v1/hospital-map")
    assert response.status_code == 200
    floors = response.json()["floors"]
    assert {floor["level"]: floor["label"] for floor in floors} == FLOORS
    mapped = {room["code"]: (floor, room) for floor in floors for room in floor["rooms"]}
    rooms = list_rooms(db_session)
    assert len(mapped) == counts["rooms"] == len(rooms)

    doctors = [d for _, room in mapped.values() for d in room["doctors"]]
    assert len({d["id"] for d in doctors}) == len(seed_directory.DOCTORS)
    for room in rooms:
        floor, display = mapped[room.code]
        assert floor["level"] == room.floor
        assert display["name"] == room.name and display["purpose"] == room.purpose
        assert display["block"] == room.block and display["directions"]
        citations, _, sufficient = RAGRetriever.retrieve(
            db_session, query=f"What happens in room {room.code}?", top_k=1, min_similarity=0.99
        )
        assert sufficient and citations[0].source_key == f"hospital-rooms/{room.code}"
        assert floor["label"] in citations[0].snippet and display["name"] in citations[0].snippet
        assert all(d["full_name"] in citations[0].snippet for d in display["doctors"])

    vector = db_session.scalar(
        select(KnowledgeChunk.embedding)
        .join(KnowledgeDocument)
        .where(KnowledgeDocument.source_key == "hospital-rooms/A-204")
    )
    assert len(vector) > 0 and any(vector)


def test_room_aliases_duplicate_numbers_and_unknown_rooms(db_session):
    seed_directory.seed(db_session)
    KnowledgeIngestionService.ensure_seeded(db_session)
    scenarios = [
        ("Where do I get a blood draw after my consultation?", "B-002"),
        ("Where do I pick up medicines?", "A-011"),
        ("Where is the heart clinic?", "A-202"),
        ("How do I reach the MRI scan room?", "B-B03"),
        ("What is in room 310 in Block C?", "C-310"),
    ]
    for question, code in scenarios:
        citations, _, sufficient = RAGRetriever.retrieve(db_session, query=question)
        assert sufficient and citations[0].source_key == f"hospital-rooms/{code}", question

    citations, _, sufficient = RAGRetriever.retrieve(db_session, query="Where is room 310?")
    assert sufficient
    assert {c.source_key for c in citations} == {
        "hospital-rooms/A-310",
        "hospital-rooms/B-310",
        "hospital-rooms/C-310",
    }
    assert RAGRetriever.retrieve(db_session, query="What is in room A-999?") == ([], 0.0, False)


def test_map_slots_update_after_booking_and_cancellation(client, db_session):
    seed_directory.seed(db_session)
    doctor = db_session.scalar(select(Doctor).where(Doctor.doctor_code == "DOC-CARDIO-01"))
    patient = Patient(patient_code="PT-NAV", first_name="Demo", last_name="Patient")
    db_session.add(patient)
    db_session.commit()
    params = {"doctor_id": str(doctor.id), "target_date": date(2026, 12, 21).isoformat()}
    initial = client.get("/api/v1/hospital-map/slots", params=params)
    assert initial.status_code == 200 and initial.headers["Cache-Control"] == "no-store"
    first = initial.json()[0]
    booking = Appointment(
        doctor_id=doctor.id,
        patient_id=patient.id,
        scheduled_at=datetime.fromisoformat(first["scheduled_at"]),
        duration_minutes=first["duration_minutes"],
        status=AppointmentStatus.CONFIRMED,
    )
    db_session.add(booking)
    db_session.commit()
    assert first not in client.get("/api/v1/hospital-map/slots", params=params).json()

    booking.status = AppointmentStatus.CANCELLED
    db_session.commit()
    assert first in client.get("/api/v1/hospital-map/slots", params=params).json()

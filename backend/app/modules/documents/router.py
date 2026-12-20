from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.core.exceptions import NotFoundError
from app.core.hospital_time import to_hospital
from app.db.session import get_db
from app.modules.appointments.service import AppointmentService
from app.modules.auth.models import User, UserRole
from app.modules.billing.service import BillingService
from app.modules.documents import pdf
from app.modules.lab.service import LabService
from app.modules.patients.service import PatientService
from app.modules.pharmacy.service import PharmacyService

router = APIRouter(prefix="/documents", tags=["Documents"])

Db = Annotated[Session, Depends(get_db)]
PatientUser = Annotated[User, Depends(require_roles(UserRole.PATIENT))]


@router.get("/{kind}/{doc_id}.pdf", summary="Download a released record as PDF")
def download(
    kind: Literal["lab", "prescription", "invoice", "appointment"],
    doc_id: UUID,
    actor: PatientUser,
    db: Db,
) -> Response:
    patient = PatientService.resolve_patient_for_actor(db, actor=actor, requested_patient_id=None)
    # Only actor-scoped services supply data, so another patient's id is simply not found.
    if kind == "lab":
        rows, build, stamp = (
            LabService.released_for_patient(db, actor=actor),
            pdf.lab_pdf,
            "released_at",
        )
    elif kind == "appointment":
        rows, build, stamp = (
            AppointmentService.list_for_actor(db, actor=actor),
            pdf.appointment_pdf,
            "scheduled_at",
        )
    elif kind == "prescription":
        rows, build, stamp = (
            PharmacyService.for_patient(db, actor=actor),
            pdf.prescription_pdf,
            "issued_at",
        )
    else:
        rows, build, stamp = (
            BillingService.invoices_for_patient(db, actor=actor),
            pdf.invoice_pdf,
            "created_at",
        )
    row = next((r for r in rows if r.id == doc_id), None)
    if row is None:
        raise NotFoundError("Document not found.")
    when = getattr(row, stamp)
    name = {"lab": "lab-report", "appointment": "appointment-slip"}.get(kind, kind)
    day = to_hospital(when).date().isoformat() if when else "undated"
    filename = f"{name}-{day}-{str(doc_id)[:8]}.pdf"
    return Response(
        build(patient, row),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )

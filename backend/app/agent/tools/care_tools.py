"""Care-coordination tools: symptom routing, doctor profiles, care messages, results, bills.

Every tool resolves the patient from the authenticated actor (never from model input) and calls
the owning domain service. Patient-facing service views already exclude internal staff notes.
"""

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.agent.policies import ActionRiskTier
from app.agent.tool_registry import RegisteredTool, ToolExecutionContext
from app.modules.auth.models import UserRole
from app.modules.billing.service import BillingService
from app.modules.care.models import CareQueue, CareTaskKind, ConsultMode
from app.modules.care.schemas import CareTaskCreate, CareTaskPatientRead
from app.modules.care.service import CLOSED_STATUSES, CareService, doctor_modes
from app.modules.departments.service import DepartmentService
from app.modules.doctors.models import Doctor
from app.modules.doctors.service import DoctorService
from app.modules.lab.service import LabService
from app.modules.pharmacy.service import PharmacyService

PATIENT_ONLY = (UserRole.PATIENT,)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


# ---- doctors -------------------------------------------------------------------------------


class DoctorProfileItem(BaseModel):
    doctor_id: str
    department_id: str
    full_name: str
    specialisation: str
    department_name: str | None = None
    floor_location: str | None = None
    room: str | None = None
    qualifications: str | None = None
    years_experience: int | None = None
    bio: str | None = None
    languages: list[str] = Field(default_factory=list)
    modes: list[str] = Field(default_factory=list)
    consultation_fee: int | None = None
    matched_terms: list[str] = Field(default_factory=list)


def _profile(doc: Doctor, dept: Any, matched: list[str] | None = None) -> DoctorProfileItem:
    return DoctorProfileItem(
        doctor_id=str(doc.id),
        department_id=str(doc.department_id),
        full_name=doc.full_name,
        specialisation=doc.specialisation,
        department_name=dept.name if dept else None,
        floor_location=dept.floor_location if dept else None,
        room=doc.room,
        qualifications=doc.qualifications,
        years_experience=doc.years_experience,
        bio=doc.bio,
        languages=list(doc.languages or []),
        modes=doctor_modes(doc),
        consultation_fee=doc.consultation_fee,
        matched_terms=matched or [],
    )


class MatchSymptomsInput(BaseModel):
    text: str = Field(min_length=2, max_length=500, description="The patient's own words.")
    limit: int = Field(default=3, ge=1, le=5)


class DoctorListOutput(BaseModel):
    summary: str
    count: int
    doctors: list[DoctorProfileItem]


def _handle_match_symptoms(ctx: ToolExecutionContext, args: MatchSymptomsInput) -> DoctorListOutput:
    rows = DoctorService.find_for_symptoms(ctx.db, text=args.text, limit=args.limit)
    items = [_profile(d, dept, terms) for d, dept, terms in rows]
    return DoctorListOutput(
        summary=f"Matched the symptoms to {len(items)} doctor(s).",
        count=len(items),
        doctors=items,
    )


class LookupDoctorInput(BaseModel):
    doctor_name: str | None = Field(default=None, max_length=120)
    specialisation_or_department: str | None = Field(default=None, max_length=120)


def _handle_lookup_doctor(ctx: ToolExecutionContext, args: LookupDoctorInput) -> DoctorListOutput:
    depts = {d.id: d for d in DepartmentService.list_departments(ctx.db, active_only=True)}
    query = (args.specialisation_or_department or "").strip().lower()
    dept_id = next((d.id for d in depts.values() if query and query in d.name.lower()), None)
    doctors = DoctorService.list_doctors(
        ctx.db,
        department_id=dept_id,
        specialisation=None if dept_id else (args.specialisation_or_department or None),
        active_only=True,
    )
    if args.doctor_name:
        parts = [
            t
            for t in re.findall(r"[^\W\d_]+", args.doctor_name.lower())
            if t not in {"dr", "doctor"}
        ]
        if parts:
            doctors = [d for d in doctors if all(t in d.full_name.lower() for t in parts)]
    items = [_profile(d, depts.get(d.department_id)) for d in doctors[:5]]
    return DoctorListOutput(
        summary=f"Found {len(doctors)} doctor(s).", count=len(doctors), doctors=items
    )


# ---- results, prescriptions, bills ---------------------------------------------------------


class EmptyInput(BaseModel):
    pass


class LabResultItem(BaseModel):
    analyte: str
    value: str
    unit: str | None = None
    reference_range: str | None = None
    flag: str | None = None


class LabOrderItem(BaseModel):
    order_id: str
    test_name: str
    ordering_doctor_name: str | None = None
    released_at: str | None = None
    results: list[LabResultItem]


class LabResultsOutput(BaseModel):
    summary: str
    count: int
    orders: list[LabOrderItem]
    pending: list[str] = Field(default_factory=list)


class LabResultsInput(BaseModel):
    include_pending: bool = False


def _handle_lab_results(ctx: ToolExecutionContext, args: LabResultsInput) -> LabResultsOutput:
    orders = LabService.released_for_patient(ctx.db, actor=ctx.actor)
    items = [
        LabOrderItem(
            order_id=str(o.id),
            test_name=o.test_name,
            ordering_doctor_name=o.ordering_doctor_name,
            released_at=_iso(o.released_at),
            results=[
                LabResultItem(
                    analyte=r.analyte,
                    value=r.value,
                    unit=r.unit,
                    reference_range=r.reference_range,
                    flag=r.flag,
                )
                for r in o.results
            ],
        )
        for o in orders
    ]
    pending = LabService.pending_test_names(ctx.db, actor=ctx.actor) if args.include_pending else []
    return LabResultsOutput(
        summary=f"Found {len(items)} released result set(s).",
        count=len(items),
        orders=items,
        pending=pending,
    )


class RxItem(BaseModel):
    drug: str
    strength: str | None = None
    form: str | None = None
    dose: str | None = None
    frequency: str | None = None
    duration: str | None = None
    quantity: int | None = None


class PrescriptionItemOut(BaseModel):
    prescription_id: str
    doctor_name: str | None = None
    issued_at: str
    status: str
    items: list[RxItem]
    pharmacy_note: str | None = None
    quote_total: int | None = None


class PrescriptionsOutput(BaseModel):
    summary: str
    count: int
    prescriptions: list[PrescriptionItemOut]


def _handle_prescriptions(ctx: ToolExecutionContext, _args: EmptyInput) -> PrescriptionsOutput:
    rows = PharmacyService.for_patient(ctx.db, actor=ctx.actor)
    items = [
        PrescriptionItemOut(
            prescription_id=str(r.id),
            doctor_name=r.doctor_name,
            issued_at=r.issued_at.isoformat(),
            status=r.status.value,
            items=[RxItem(**i.model_dump()) for i in r.items],
            pharmacy_note=r.pharmacy_note,
            quote_total=r.quote_total,
        )
        for r in rows
    ]
    return PrescriptionsOutput(
        summary=f"Found {len(items)} prescription(s).", count=len(items), prescriptions=items
    )


class InvoiceItemOut(BaseModel):
    invoice_id: str
    total: int
    insurance_covered: int
    patient_due: int
    status: str
    due_date: str | None = None
    created_at: str
    description: str | None = None


class InvoicesOutput(BaseModel):
    summary: str
    count: int
    invoices: list[InvoiceItemOut]


def _handle_invoices(ctx: ToolExecutionContext, _args: EmptyInput) -> InvoicesOutput:
    rows = BillingService.invoices_for_patient(ctx.db, actor=ctx.actor)
    items = [
        InvoiceItemOut(
            invoice_id=str(r.id),
            total=r.total,
            insurance_covered=r.insurance_covered,
            patient_due=r.patient_due,
            status=r.status.value,
            due_date=r.due_date.isoformat() if r.due_date else None,
            created_at=r.created_at.isoformat(),
            description=", ".join(i.description for i in r.items[:3]) or None,
        )
        for r in rows
    ]
    return InvoicesOutput(
        summary=f"Found {len(items)} invoice(s).", count=len(items), invoices=items
    )


# ---- care messages and tasks ---------------------------------------------------------------


class UnreadMessageItem(BaseModel):
    task_id: str
    subject: str
    author_role: str
    author_name: str | None = None
    body: str
    created_at: str


class UnreadMessagesOutput(BaseModel):
    summary: str
    count: int
    messages: list[UnreadMessageItem]


def _handle_unread(ctx: ToolExecutionContext, _args: EmptyInput) -> UnreadMessagesOutput:
    rows = CareService.unread_for_patient(ctx.db, actor=ctx.actor)
    items = [
        UnreadMessageItem(
            task_id=str(m.task_id),
            subject=m.task_subject,
            author_role=m.author_role,
            author_name=m.author_name,
            body=m.body,
            created_at=m.created_at.isoformat(),
        )
        for m in rows
    ]
    return UnreadMessagesOutput(
        summary=f"{len(items)} unread message(s).", count=len(items), messages=items
    )


class MarkReadInput(BaseModel):
    task_ids: list[UUID] = Field(min_length=1, max_length=20)


class MarkReadOutput(BaseModel):
    summary: str
    marked: int


def _handle_mark_read(ctx: ToolExecutionContext, args: MarkReadInput) -> MarkReadOutput:
    total = sum(CareService.mark_read(ctx.db, actor=ctx.actor, task_id=t) for t in args.task_ids)
    return MarkReadOutput(summary=f"Marked {total} message(s) as read.", marked=total)


class CareTaskItem(BaseModel):
    task_id: str
    queue: str
    kind: str
    subject: str
    status: str
    doctor_name: str | None = None
    consult_mode: str | None = None
    meeting_url: str | None = None
    updated_at: str
    unread_count: int = 0
    last_staff_author: str | None = None
    last_staff_message: str | None = None


class CareTasksOutput(BaseModel):
    summary: str
    count: int
    tasks: list[CareTaskItem]


def _task_item(t: CareTaskPatientRead) -> CareTaskItem:
    staff = [m for m in t.messages if m.author_role != "patient"]
    last = staff[-1] if staff else None
    return CareTaskItem(
        task_id=str(t.id),
        queue=t.queue.value,
        kind=t.kind.value,
        subject=t.subject,
        status=t.status.value,
        doctor_name=t.assigned_doctor_name,
        consult_mode=t.consult_mode.value if t.consult_mode else None,
        meeting_url=t.meeting_url,
        updated_at=t.updated_at.isoformat(),
        unread_count=t.unread_count,
        last_staff_author=(last.author_name or last.author_role) if last else None,
        last_staff_message=last.body if last else None,
    )


def _handle_list_tasks(ctx: ToolExecutionContext, _args: EmptyInput) -> CareTasksOutput:
    tasks = CareService.list_for_patient(ctx.db, actor=ctx.actor)
    items = [_task_item(t) for t in tasks]
    open_n = sum(1 for t in tasks if t.status not in CLOSED_STATUSES)
    return CareTasksOutput(
        summary=f"{open_n} open request(s), {len(items)} in total.", count=len(items), tasks=items
    )


class CreateCareTaskInput(BaseModel):
    queue: CareQueue
    kind: CareTaskKind
    subject: str = Field(min_length=2, max_length=200)
    message: str = Field(min_length=1, max_length=4000)
    assigned_doctor_id: UUID | None = None
    consult_mode: ConsultMode | None = None
    preferred_time: datetime | None = None
    related_id: UUID | None = None


class CareTaskCreatedOutput(BaseModel):
    summary: str
    task_id: str
    queue: str
    kind: str
    status: str
    doctor_name: str | None = None
    consult_mode: str | None = None
    preferred_time: str | None = None
    meeting_url: str | None = None


def _created(task: CareTaskPatientRead, summary: str) -> CareTaskCreatedOutput:
    return CareTaskCreatedOutput(
        summary=summary,
        task_id=str(task.id),
        queue=task.queue.value,
        kind=task.kind.value,
        status=task.status.value,
        doctor_name=task.assigned_doctor_name,
        consult_mode=task.consult_mode.value if task.consult_mode else None,
        preferred_time=_iso(task.preferred_time),
        meeting_url=task.meeting_url,
    )


def _handle_create_task(
    ctx: ToolExecutionContext, args: CreateCareTaskInput
) -> CareTaskCreatedOutput:
    task = CareService.create_task(
        ctx.db, actor=ctx.actor, payload=CareTaskCreate(**args.model_dump())
    )
    assert isinstance(task, CareTaskPatientRead)
    return _created(task, f"Sent a {task.kind.value} request to the {task.queue.value} queue.")


class ReplyCareTaskInput(BaseModel):
    task_id: UUID
    body: str = Field(min_length=1, max_length=4000)


def _handle_reply_task(
    ctx: ToolExecutionContext, args: ReplyCareTaskInput
) -> CareTaskCreatedOutput:
    task = CareService.add_patient_message(
        ctx.db, actor=ctx.actor, task_id=args.task_id, body=args.body
    )
    return _created(task, "Added your reply to the conversation.")


class RefillInput(BaseModel):
    prescription_id: UUID
    message: str | None = Field(default=None, max_length=1000)


def _handle_refill(ctx: ToolExecutionContext, args: RefillInput) -> CareTaskCreatedOutput:
    task = PharmacyService.request_refill(
        ctx.db, actor=ctx.actor, prescription_id=args.prescription_id, message=args.message
    )
    return _created(task, "Sent a refill request to the pharmacy.")


def _tool(
    name: str,
    description: str,
    label: str,
    inp: type[BaseModel],
    out: type[BaseModel],
    handler: Any,
    tier: ActionRiskTier = ActionRiskTier.READ_LOW_RISK,
) -> RegisteredTool:
    return RegisteredTool(
        name=name,
        category="care",
        description=description,
        activity_label=label,
        input_schema=inp,
        output_schema=out,
        risk_tier=tier,
        allowed_roles=PATIENT_ONLY,
        handler=handler,
    )


def build_care_tools() -> list[RegisteredTool]:
    """Care coordination tools; all patient-only and scoped to the signed-in patient."""
    write = ActionRiskTier.CONFIRMATION_REQUIRED
    return [
        _tool(
            "match_symptoms_to_doctors",
            "Route the patient's own symptom words to matching doctors by keyword. "
            "Never diagnoses.",
            "Matching your symptoms to a specialty...",
            MatchSymptomsInput,
            DoctorListOutput,
            _handle_match_symptoms,
        ),
        _tool(
            "lookup_doctor_profile",
            "Find doctors by name or department with profile, consult modes and room.",
            "Looking up the doctor...",
            LookupDoctorInput,
            DoctorListOutput,
            _handle_lookup_doctor,
        ),
        _tool(
            "get_released_lab_results",
            "Read the patient's released lab results verbatim. Never interpret them.",
            "Checking released test results...",
            LabResultsInput,
            LabResultsOutput,
            _handle_lab_results,
        ),
        _tool(
            "get_my_prescriptions",
            "List the patient's prescriptions and their pharmacy status.",
            "Checking your prescriptions...",
            EmptyInput,
            PrescriptionsOutput,
            _handle_prescriptions,
        ),
        _tool(
            "get_my_invoices",
            "List the patient's invoices: totals, insurance, amount due.",
            "Checking your bills...",
            EmptyInput,
            InvoicesOutput,
            _handle_invoices,
        ),
        _tool(
            "get_unread_care_messages",
            "Unread patient-visible messages from the care team.",
            "Checking messages from your care team...",
            EmptyInput,
            UnreadMessagesOutput,
            _handle_unread,
        ),
        _tool(
            "mark_care_messages_read",
            "Mark care-team message threads as read after they were read out.",
            "Marking messages as read...",
            MarkReadInput,
            MarkReadOutput,
            _handle_mark_read,
        ),
        _tool(
            "list_my_care_tasks",
            "The patient's care requests and threads (patient-visible content only).",
            "Checking your care requests...",
            EmptyInput,
            CareTasksOutput,
            _handle_list_tasks,
        ),
        _tool(
            "create_care_task",
            "Send a request or question to a care queue or doctor, after explicit confirmation.",
            "Sending your request to the care team...",
            CreateCareTaskInput,
            CareTaskCreatedOutput,
            _handle_create_task,
            write,
        ),
        _tool(
            "reply_care_task",
            "Add the patient's reply to a care thread, after explicit confirmation.",
            "Sending your reply...",
            ReplyCareTaskInput,
            CareTaskCreatedOutput,
            _handle_reply_task,
            write,
        ),
        _tool(
            "request_prescription_refill",
            "Ask the pharmacy to refill a prescription, after explicit confirmation.",
            "Requesting your refill...",
            RefillInput,
            CareTaskCreatedOutput,
            _handle_refill,
            write,
        ),
    ]

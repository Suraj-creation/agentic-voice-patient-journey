# Phase 11 contract: full-service assistant, hospital data, admin console

This contract fixes the interfaces between three parallel workstreams so that each one can build against the others without waiting. If a field must change, update this file in the same change.

## Ownership (disjoint files)

| Workstream | Owns |
| --- | --- |
| B1: directory data and admin API (phase 1) | `backend/app/modules/{doctors,departments,admin}/**`, `backend/app/scripts/seed_directory.py`, `backend/app/scripts/seed_staff.py`, one Alembic revision, its own `include_router` line in `main.py`, `backend/tests/**/test_phase11_data_*`, `test_phase11_admin_*` |
| B2: care coordination (phase 1) | `backend/app/modules/auth/models.py` (new roles), `backend/app/modules/{care,consultations,lab,pharmacy,billing}/**`, `backend/app/scripts/seed_care.py`, one Alembic revision, its own `include_router` lines in `main.py`, `models_registry.py`, `backend/tests/**/test_phase11_care_*` |
| C: frontend (phase 1 shell and restyle, phase 2 new pages) | `frontend/**` |
| A: agent (phase 2, after B lands) | `backend/app/agent/**`, `backend/app/modules/ai_assistant/**`, `backend/app/modules/rag/**`, `backend/data/knowledge_base/**`, `backend/tests/**/test_phase11_agent_*` |

Only B1 and B2 add Alembic revisions. Each makes one revision from head `5711ef49bd04`, and the coordinator merges the two heads. Edit `main.py` and `models_registry.py` with small `Edit` insertions only, never a whole-file rewrite, because both B workstreams touch them.

## Data model additions (B)

`doctors` gains:

| Field | Type | Notes |
| --- | --- | --- |
| `qualifications` | str, nullable | Example: "MBBS, MD (Medicine), DM (Cardiology)" |
| `bio` | text, nullable | Two to four plain sentences, third person |
| `years_experience` | int, nullable | |
| `languages` | JSON list[str] | Example: `["English","Hindi","Kannada"]` |
| `conditions_treated` | JSON list[str] | Lower-case patient words, e.g. `["knee pain","joint pain","fracture","back pain"]` |
| `consultation_modes` | JSON list[str] | Subset of `in_person`, `video`, `phone` |
| `consultation_fee` | int, nullable | INR |
| `room` | str, nullable | Example: "OPD Block B, Room 214" |

`departments` gains `description` (text), `location` (str) and `symptom_keywords` (JSON list[str]), unless equivalent fields already exist.

Consultation requests are care tasks of kind `consult` (see Care coordination). A doctor's reply is a patient-visible task message, and a staff-only note is an internal message.

An audit row is written for every admin write and every consult status change. Use the existing audit and logging facility if there is one; otherwise add an `audit_events` table (actor, action, entity, entity_id, summary, at).

## Care coordination (B2)

The two-way relay between patient and staff uses **care tasks**, following the "care task and communications" record in `VOICE_COORDINATION_ARCHITECTURE.md` and the permission matrix in `PATIENT_JOURNEY_AND_ACCESS.md`.

New roles in `UserRole`: `pharmacist`, `lab_technician` and `billing`. Patient, receptionist, nurse, doctor and admin stay.

`care_tasks` is a generalisation of `consult_requests`, which becomes a task of kind `consult`. Its fields:

| Field | Type | Notes |
| --- | --- | --- |
| `id` | UUID | |
| `patient_id` | FK | |
| `queue` | enum | `doctor`, `nursing`, `pharmacy`, `lab`, `billing`, `front_desk` |
| `kind` | enum | `question`, `consult`, `callback`, `refill`, `report_request`, `billing_query`, `outbound` |
| `assigned_doctor_id` | FK doctors, nullable | Required for queue `doctor` |
| `assigned_user_id` | nullable | |
| `subject` | str | |
| `consult_mode` | nullable | `video`, `phone` or `in_person` |
| `preferred_time`, `scheduled_at` | timestamptz, nullable | |
| `meeting_url` | str, nullable | |
| `status` | enum | `open`, `in_progress`, `waiting_patient`, `scheduled`, `resolved`, `declined`, `cancelled`, `escalated` |
| `priority` | enum | `routine`, `soon`, `urgent` |
| `escalate_after` | timestamptz | |
| `created_by_user_id` | FK users | |
| `created_at`, `updated_at` | | |

`care_task_messages`:

| Field | Type | Notes |
| --- | --- | --- |
| `id` | UUID | |
| `task_id` | FK care_tasks | |
| `author_user_id` | FK users | |
| `author_role` | str | |
| `visibility` | enum | `patient` or `internal`. Internal messages are never returned to patients or to the assistant. |
| `body` | text | |
| `created_at` | | |
| `read_by_patient_at` | timestamptz, nullable | |

Staff can start an `outbound` task to a patient, for example "your report is ready, please book a review". Patient-visible staff messages create a notification. The assistant reads unread staff messages at the start of the next turn or voice session and offers them.

Domain records are read-only to the assistant and owned by role staff:
- `lab_orders`: patient, ordering doctor, test name, prep instructions, status (`ordered`, `scheduled`, `sample_collected`, `resulted`, `released`) and scheduled_at. `lab_results` holds the order, analyte, value, unit, reference range, flag, released_at and released_by. Patients and the assistant only see results that have been released. The assistant reads values and ranges verbatim and never interprets them; it offers to ask the doctor.
- `prescriptions`: patient, doctor, issued_at, status (`issued`, `sent_to_pharmacy`, `ready`, `dispensed`, `cancelled`), items as JSON (drug, strength, form, dose, frequency, duration, quantity), pharmacy_note and a quote_total in INR. Doctors issue prescriptions, pharmacists set status and quote, and patients may request a refill, which creates a pharmacy task.
- `invoices`: patient, visit or appointment reference, items as JSON (description, amount), total, insurance_covered, patient_due, status (`unpaid`, `partially_paid`, `paid`, `waived`) and due_date. `payments` records invoice, amount, method (`counter_cash`, `counter_card`, `upi_at_counter`, `insurance`), recorded_by and recorded_at. Billing staff record payments, and there is no online payment gateway in this phase. Patients may raise a billing query, which creates a billing task.

### Care HTTP API (B2), prefix `/api/v1`

- `POST /care/tasks`: a patient creates a task in their own name (queue, kind, subject, message, assigned_doctor_id?, consult_mode?, preferred_time?). Staff may create `outbound` tasks.
- `GET /care/tasks/mine` and `GET /care/tasks/{id}`: patient-visible messages only, for the patient.
- `POST /care/tasks/{id}/messages`: a patient replies, or staff reply with `visibility`.
- `POST /care/tasks/{id}/cancel`: patient.
- `GET /care/inbox?queue=&status=`: staff see the queues their role serves. Doctors see their assigned tasks, nurses `nursing`, pharmacists `pharmacy`, lab technicians `lab`, billing staff `billing`, receptionists `front_desk` and admins all of them.
- `PATCH /care/tasks/{id}`: staff update status, scheduled_at, assigned_user_id and priority.
- `GET /lab/orders/mine`: patient, released results only. `GET|POST /lab/orders` and `POST /lab/orders/{id}/results` and `/release`: lab staff and doctors.
- `GET /prescriptions/mine` and `POST /prescriptions/{id}/refill`: patient. `GET /prescriptions` and `PATCH /prescriptions/{id}`: pharmacist and doctor. `POST /prescriptions`: doctor.
- `GET /billing/invoices/mine`: patient. `GET /billing/invoices`, `POST /billing/invoices` and `POST /billing/invoices/{id}/payments`: billing staff and admin.
- `GET /care/unread`: the patient's unread patient-visible messages. `POST /care/tasks/{id}/read`.

The services the agent calls are `CareService.create_task`, `CareService.list_for_patient`, `CareService.unread_for_patient`, `LabService.released_for_patient`, `PharmacyService.for_patient` and `PharmacyService.request_refill`, plus `BillingService.invoices_for_patient`. The signatures mirror the HTTP bodies and take `actor: User`.

`seed_care.py` seeds the following, all synthetic and labelled as seed data:
- staff accounts for one pharmacist, one lab technician and one billing user, with passwords appended to `backend/seed_credentials.local.txt`;
- a demo clinical history for every existing patient account: one past completed visit, one lab order with released results, one prescription in status `ready` with a quote, one unpaid invoice with insurance split, and one outbound message from the doctor saying the reports are ready.

## Service functions the agent calls (B provides, A consumes)

```python
# Consultations are CareService.create_task(queue='doctor', kind='consult', assigned_doctor_id=..., consult_mode=...).
# The service rejects an inactive doctor or a mode the doctor does not offer (doctor.consultation_modes), and notifies the doctor.

# app/modules/doctors/service.py (existing class, extended)
DoctorService.find_for_symptoms(db, *, text: str, limit: int = 3) -> list[tuple[Doctor, Department, list[str]]]
    # Matches words in text against doctor.conditions_treated and department.symptom_keywords.
    # Returns doctors with the matched terms, best first. Never infers a diagnosis.
```

## HTTP API (B provides, C consumes). Prefix `/api/v1`

Consultations use the care API (B2), with `kind=consult` and `queue=doctor`.

Admin, requiring `require_roles(ADMIN)`:
- `GET /admin/overview`: counts, today's appointments, appointments per day for 14 days, appointments by department, open care tasks by queue, registrations by status, escalated tasks, unpaid invoice total, and lab results awaiting release.
- `GET|POST /admin/departments`, `PATCH|DELETE /admin/departments/{id}`.
- `GET|POST /admin/doctors`, `PATCH /admin/doctors/{id}` (all profile fields plus `is_active`), `GET|PUT /admin/doctors/{id}/availability` (replaces the whole window list).
- `GET /admin/patients?q=` and `GET /admin/appointments?date=&status=&doctor_id=`.
- `GET /admin/users`, `POST /admin/users` (create a staff account with a role), `PATCH /admin/users/{id}` (role, is_active).
- `GET /admin/audit?limit=`.
- `GET /admin/system`: database dialect, row counts per table, and knowledge base document count. No secrets.

Knowledge admin (A owns, extends `rag/router.py`, admin only):
- `GET /admin/knowledge/topics`: list of `{topic, title, documents: [{filename, title, updated_at, chars}]}`.
- `GET /admin/knowledge/{topic}/{filename}`, `PUT /admin/knowledge/{topic}/{filename}` (markdown body; re-ingests), and `DELETE` on the same path.

## Seed data (B)

These run idempotently from `python -m app.scripts.seed_directory` (extended) and a new `python -m app.scripts.seed_staff`:
- **Departments:** about 16, each with description, location and symptom keywords. Cardiology, General Medicine, Orthopedics, Pediatrics, Dermatology, Neurology, ENT, Obstetrics & Gynecology, Ophthalmology, Gastroenterology, Pulmonology, Endocrinology, Nephrology & Urology, Psychiatry, Dental, Physiotherapy & Rehab. Emergency, Radiology, Laboratory and Pharmacy are service departments without OPD booking.
- **Doctors:** 2 to 3 per clinical department with full profiles and availability. Keep the 9 existing doctors and their codes.
- **Staff accounts:** one admin ("Hospital Administrator"), one receptionist, one nurse, and a doctor login linked to each of the 9 original doctors. Passwords are random and written only to `backend/seed_credentials.local.txt`, never printed and never placed in docs.

## Agent behaviour (A)

- The classifier returns `AgentIntent` values directly from an enumerated list with descriptions. New intents: `REGISTER_PATIENT`, `REQUEST_CONSULTATION`, `SYMPTOM_TRIAGE`, `CAPABILITIES` and `SMALL_TALK`. `SUBMIT_REGISTRATION`, `UPDATE_PROFILE` and the others remain.
- The default intent is conversational guidance, not FAQ search. The assistant never answers only "contact staff". Each reply gives the next actionable step.
- Knowledge comes from topic folders: `get_hospital_knowledge(topic)` loads a whole topic. Live facts (doctors, slots, consults, appointments) come from services.
- Every write (registration, consult request, booking, profile change) reads back its details and needs an explicit yes.
- The agent describes doctor personas and never speaks as a doctor.

## Information architecture (C)

### Patient portal (`/patient`)

| Group | Pages |
| --- | --- |
| Assistant | Care Assistant (`/patient/assistant`, the home) |
| My care | Overview (`/patient`), Appointments (`/patient/appointments`, booking at `/patient/appointments/book`), Messages (`/patient/messages`, care-team threads, phase 2), Test results (`/patient/results`, phase 2), Prescriptions (`/patient/prescriptions`, phase 2), Bills & payments (`/patient/billing`, phase 2) |
| My journey | Journey (`/patient/journey`), Registration (`/patient/registration`), Visit & queue (`/patient/visits`), Discharge (`/patient/discharge`), Follow-ups (`/patient/follow-ups`) |
| Find care | Doctors & departments (`/patient/doctors`) |
| Account | Profile & settings (`/patient/profile`) |

### Staff and management portal (`/staff`)

Navigation is filtered by role. Each entry lists the roles that see it.

| Group | Pages and roles |
| --- | --- |
| Operations | Overview (all staff); Queue (receptionist, nurse, doctor, admin); Appointments (receptionist, doctor, admin); Registrations (receptionist, admin); Discharge (doctor, nurse, admin); Follow-ups (doctor, nurse, admin) |
| Care inbox | Inbox (`/staff/inbox`, phase 2: every staff role, queue-filtered) |
| Clinical services | Lab (`/staff/lab`, lab_technician, doctor, admin); Pharmacy (`/staff/pharmacy`, pharmacist, doctor, admin); Billing (`/staff/billing`, billing, admin), all phase 2 |
| Administration (admin only) | Dashboard (`/staff/admin`, KPIs and charts); Directory (`/staff/admin/directory`, departments, doctors, availability); People (`/staff/admin/users`, staff accounts and patients); Knowledge base (`/staff/admin/knowledge`); Audit log (`/staff/admin/audit`); System & data (`/staff/admin/system`). All phase 2. |

Phase 1 adds navigation entries only for pages that exist, so there are no placeholder routes. Phase 2 adds the rest once the APIs exist.

# Patient Journey State Machine Rules

These rules describe the current episode state machine. The [longitudinal journey specification](PATIENT_JOURNEY_AND_ACCESS.md) defines how new department and partner tasks will run alongside these episode stages. Its clinician-only discharge approval is a target control.

The Patient Journey State Management System is **authoritatively controlled by the FastAPI backend** (`app/modules/journeys/state_machine.py` and `JourneyService`) and persisted in PostgreSQL (`patient_journeys` and immutable `journey_events`). Neither the frontend nor any LLM may advance or mutate journey stages directly.

---

## 1. Canonical Stages & Statuses

### Stages (`JourneyStage`)
1. `ENQUIRY` — Initial patient enquiry and triage orientation.
2. `APPOINTMENT` — Confirmed appointment booked via backend slot validation.
3. `REGISTRATION` — Pre-registration intake submitted **and verified** by hospital staff.
4. `VISIT` — Patient checked in at hospital; active outpatient visit / queue tracking.
5. `DISCHARGE` — Visit discharge instructions **approved** by authorised clinical staff (`doctor` or `admin`).
6. `FOLLOW_UP` — Post-discharge follow-up scheduled with patient reminder.
7. `COMPLETED` — Terminal stage after all required tasks and follow-ups finish.

### Lifecycle Statuses (`JourneyStatus`)
- `active` — Normal progression allowed.
- `interrupted` — Journey paused with recorded `interruption_reason`; stage transitions are blocked until resumed (`POST /journeys/{id}/resume`).
- `on_hold` — Resumable hold state.
- `completed` — Terminal finished state (`completed_at` recorded).
- `cancelled` — Terminal cancelled state.

---

## 2. State Transition Diagram

```mermaid
stateDiagram-v2
    [*] --> ENQUIRY : POST /journeys

    ENQUIRY --> APPOINTMENT : Backend appointment booking confirmed
    ENQUIRY --> REGISTRATION : Walk-in registration verified by staff

    APPOINTMENT --> APPOINTMENT : Atomic reschedule confirmed
    APPOINTMENT --> REGISTRATION : Registration verified by staff
    APPOINTMENT --> VISIT : Check-in (requires verified registration)
    APPOINTMENT --> ENQUIRY : Appointment cancelled (no active bookings left)

    REGISTRATION --> VISIT : Check-in confirmed
    REGISTRATION --> APPOINTMENT : Additional appointment booked

    VISIT --> DISCHARGE : Discharge approved by doctor/admin

    DISCHARGE --> FOLLOW_UP : Follow-up scheduled
    DISCHARGE --> COMPLETED : Complete (if no open follow-ups)

    FOLLOW_UP --> APPOINTMENT : Follow-up appointment booked
    FOLLOW_UP --> COMPLETED : Complete (after follow-ups closed)

    COMPLETED --> [*]
```

---

## 3. Complete Transition & Policy Guard Rules

| From Stage | To Stage | Triggering Action / Endpoint | Mandatory Policy & State Machine Guards |
| :--- | :--- | :--- | :--- |
| *(None)* | `ENQUIRY` | `POST /api/v1/journeys` | Authenticated patient (own) or staff. Creates `PatientJourney` (`status=active`) and logs `journey_created`. |
| `ENQUIRY` / `APPOINTMENT` / `REGISTRATION` / `FOLLOW_UP` | `APPOINTMENT` | `POST /api/v1/appointments` or `.../reschedule` | Backend DB lock (`FOR UPDATE` + `uq_appointments_active_doctor_slot`) confirms slot before advancing stage. |
| `APPOINTMENT` | `ENQUIRY` | `POST /api/v1/appointments/{id}/cancel` | Transitions back to `ENQUIRY` only when zero non-cancelled appointments remain on the journey. |
| `ENQUIRY` / `APPOINTMENT` | `REGISTRATION` | `POST /api/v1/registrations/{id}/verify` | **Policy:** Submitting registration (`POST /registrations`) only logs `registration_submitted`; stage advances to `REGISTRATION` **only** when `receptionist` or `admin` marks `verification_status=verified`. |
| `APPOINTMENT` / `REGISTRATION` | `VISIT` | `POST /api/v1/visits/check-in` | **Policy:** Requires at least one `verified` registration for the patient before a tracked journey can advance to `VISIT`. |
| `VISIT` | `DISCHARGE` | `POST /api/v1/discharge/{id}/approve` | **Policy:** Drafting discharge (`POST /discharge`) only logs `discharge_drafted`; stage advances to `DISCHARGE` **only** when `doctor` or `admin` sets `approval_status=approved`. |
| `DISCHARGE` | `FOLLOW_UP` | `POST /api/v1/follow-ups` | Staff schedules post-visit follow-up; auto-creates `follow_up_reminder` notification. |
| `DISCHARGE` / `FOLLOW_UP` | `COMPLETED` | `POST /api/v1/journeys/{id}/complete` | **Policy:** Blocked (`422`) if any `FollowUp` linked to the journey's visits remains in `scheduled` status. Sets `status=completed` and `completed_at`. |

---

## 4. Interruption, Resumption & Staff Override Rules

1. **Interruption (`POST /api/v1/journeys/{id}/interrupt`):**
   - Permitted only when `status` is `active` or `on_hold`.
   - Sets `status = interrupted`, stores `interruption_reason`, and writes `journey_interrupted` to `journey_events`.
   - **Guard:** Any stage transition while `status == interrupted` fails with `409 InvalidStateTransitionError` until resumed.
2. **Resumption (`POST /api/v1/journeys/{id}/resume`):**
   - Permitted only when `status` is `interrupted` or `on_hold`.
   - Restores `status = active` at the preserved `current_stage` and logs `journey_resumed`.
3. **Authorised Staff Override (`POST /api/v1/journeys/{id}/override`):**
   - Restricted exclusively to `admin`, `doctor`, or `receptionist`.
   - Requires an explicit audit `reason` (min 5 characters).
   - Writes an immutable `staff_override` event (`trigger_source=staff_override`, `actor_user_id`, `actor_role`, `notes=reason`) to `journey_events`.
4. **Prohibited Direct Transitions (`409 Conflict`):**
   - Jumping directly from `ENQUIRY` to `VISIT`, `DISCHARGE`, `FOLLOW_UP`, or `COMPLETED`.
   - Jumping from `APPOINTMENT` or `REGISTRATION` to `DISCHARGE`, `FOLLOW_UP`, or `COMPLETED`.
   - Moving out of `COMPLETED` without an authorised `staff_override`.
   - Advancing any stage when `status` is `interrupted`, `completed`, or `cancelled`.

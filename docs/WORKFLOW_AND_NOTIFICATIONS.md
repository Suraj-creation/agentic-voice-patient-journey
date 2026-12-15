# Hospital Workflow, Queue Wait-Time Simulation & Notification Architecture

The current scheduler serves the local in-app workflow. The [target integration design](VOICE_COORDINATION_ARCHITECTURE.md#agents-tools-and-integration) defines durable partner commands, delivery receipts, and recovery after an uncertain booking or notification outcome.

## 1. Queue Management & Simulated Wait-Time Logic

Outpatient queues are managed strictly by hospital staff through `QueueService` (`/api/v1/queue`):

- **Check-In & Ticketing**: Staff or patients check in (`POST /api/v1/visits/check-in`), and staff issue sequential per-department daily tickets (`POST /api/v1/queue/entries`, e.g., `CARDIO-001`, `CARDIO-002`).
- **Staff-Controlled Transitions**:
  - `WAITING` -> `CALLED` | `SERVING` | `SKIPPED` | `COMPLETED`
  - `CALLED` -> `SERVING` | `SKIPPED` | `COMPLETED` | `WAITING`
  - `SERVING` -> `COMPLETED` | `SKIPPED`
  - `SKIPPED` -> `WAITING` | `CALLED`
  - `COMPLETED` -> terminal (re-opening is blocked).
  - Staff can advance the next waiting ticket with one click via `POST /api/v1/queue/department/{department_id}/call-next`.
- **Simulated Wait-Time Estimate (Prototype Demo Rule)**:
  - Calculated deterministically by `compute_simulated_wait_minutes()` in `QueueService` using `ESTIMATED_MINUTES_PER_PATIENT = 12`, `position_ahead`, and active `SERVING` status (`0` min when `SERVING`/`COMPLETED`/`SKIPPED`; `3` min when `CALLED`; `5` min if next when idle; otherwise `(position_ahead + active_serving) * 12` min).
  - Every response explicitly includes `wait_time_is_synthetic_estimate: true` and `wait_time_disclaimer: "Simulated queue wait estimate for demonstration only."`
  - **AI Guardrail**: `SYSTEM_PROMPT` and `AssistantOrchestrator` forbid the LLM from estimating or inventing waiting times independently; assistant replies state only backend tool values.

---

## 2. Automated Notifications Across the Patient Journey

PostgreSQL `notifications` tracks in-app notifications (`is_read`, `delivery_status`, `scheduled_at`, `delivered_at`) emitted transactionally by domain services:

| Notification Category | Trigger Point | Initial Delivery Mode |
| --- | --- | --- |
| `appointment_confirmation` | Appointment booked / rescheduled | Immediate (`delivered`) |
| `appointment_reminder` | Scheduled 24h prior to appointment | Scheduled (`pending`) |
| `registration_update` | Staff verifies or rejects registration | Immediate (`delivered`) |
| `queue_update` | Queue ticket issued or status updated | Immediate (`delivered`) |
| `discharge_summary` | Authorised doctor/admin approves discharge | Immediate (`delivered`) |
| `follow_up_reminder` | Follow-up scheduled by staff (24h prior window) | Scheduled (`pending`) |

Patients can mark notifications read via `PATCH /api/v1/notifications/{id}/read`, and staff can inspect or trigger simulated scheduled delivery via `POST /api/v1/notifications/dispatch-due`.

---

## 3. Background Processing Evaluation: Redis & Celery vs. Modular In-Process Scheduler

### Decision: Do Not Introduce Redis or Celery in Initial Version

We evaluated introducing **Redis** (broker) + **Celery** (worker + beat scheduler) for scheduled notification delivery:

| Criterion | Redis + Celery | In-Process Async Scheduler + Postgres (`Chosen`) |
| --- | --- | --- |
| Infrastructure complexity | Adds 3 external services (Redis, Celery worker, Celery beat) | Zero extra broker services; uses primary ACID database directly |
| Failure & persistence semantics | Requires broker-to-DB synchronization | Pending reminders queried directly from ACID PostgreSQL (`delivery_status = 'pending'`) |
| Prototype suitability | Over-engineered for synthetic demo & single-node Windows host | Deterministic `dispatch_due_notifications()` tested synchronously + lifespan poll loop |

### Implementation Details
- **Domain Service (`NotificationService.dispatch_due_notifications`)**: Queries due `pending` rows (`scheduled_at <= now`, or all pending when `include_future_for_demo=true` for demo walkthroughs) and marks them `delivered`.
- **In-Process Lifespan Loop (`app/modules/notifications/scheduler.py`)**: Runs `notification_poll_loop` every 30 seconds inside FastAPI's `lifespan` when `ENVIRONMENT != "test"`, ensuring clean shutdown and zero extra infrastructure.
- **Future Upgrade Path**: If multi-worker horizontal scaling or external SMS/email webhooks are added later, `NotificationService.dispatch_due_notifications` can be invoked identically by a scheduled job or modular task queue without changing API contracts or domain models.

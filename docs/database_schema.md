# PostgreSQL Database Schema & Relationship Documentation

This is the core domain schema reference. Subsequent migrations add assistant conversations, proposals, checkpoints, knowledge records, and voice consent. See the [current assessment](CURRENT_SYSTEM_ASSESSMENT.md) and [target schema and migration boundaries](VOICE_COORDINATION_ARCHITECTURE.md#data-model-and-retention).

This document describes the 13 relational entities defined using **SQLAlchemy 2.0** and managed via **Alembic** migrations for the Patient Journey Management System.

## Design Principles

1. **UUID Primary Keys:** All 13 tables use `UUID` primary keys (`id`) to support safe distributed ID generation and future FHIR resource mapping.
2. **Timestamps:** Every entity tracks timezone-aware `created_at` and `updated_at` UTC timestamps.
3. **Enum Constraints:** All workflow and delivery statuses use constrained enum columns (`native_enum=False`) storing canonical lowercase values.
4. **Double-Booking Prevention:** `appointments` enforces a partial unique index `uq_appointments_active_doctor_slot` on `(doctor_id, scheduled_at) WHERE status != 'cancelled'`, preventing two active bookings for the same doctor and time slot while allowing cancelled slots to be rebooked.
5. **Security & Data Minimization:**
   - `users` stores `password_hash` only (never plaintext passwords).
   - No unnecessary sensitive clinical records (lab results, imaging, raw EHR notes) are stored.
6. **Future FHIR Interoperability:** Entities align cleanly with FHIR R4 (`Patient`, `Practitioner`, `Location`, `Appointment`, `EpisodeOfCare`, `Encounter`, `CarePlan`, `CommunicationRequest`).

---

## Entity Relationship Diagram (Mermaid)

```mermaid
erDiagram
    users ||--o| patients : "links optional account"
    users ||--o| doctors : "links staff account"
    users ||--o{ registrations : "verifies (staff)"
    users ||--o{ discharges : "approves (staff)"

    departments ||--o{ doctors : "employs"
    departments ||--o{ queue_entries : "queues visits"

    doctors ||--o{ doctor_availabilities : "defines weekly windows"
    doctors ||--o{ appointments : "scheduled for"
    doctors ||--o{ visits : "attends"

    patients ||--o{ patient_journeys : "initiates episodes"
    patients ||--o{ appointments : "books"
    patients ||--o{ registrations : "submits"
    patients ||--o{ visits : "attends"
    patients ||--o{ follow_ups : "receives"
    patients ||--o{ notifications : "receives"

    patient_journeys ||--o{ appointments : "includes"
    patient_journeys ||--o{ registrations : "includes"
    patient_journeys ||--o{ visits : "includes"

    appointments ||--o| visits : "converts to check-in"

    visits ||--o| queue_entries : "assigned ticket"
    visits ||--o| discharges : "produces"
    visits ||--o{ follow_ups : "schedules"

    follow_ups ||--o{ notifications : "triggers reminders"
```

---

## Table & Relationship Summary

| # | Entity (Table) | Key Columns & Constraints | Key Relationships |
| :---: | :--- | :--- | :--- |
| 1 | `User` (`users`) | `id (UUID)`, `email (UNIQUE)`, `password_hash`, `full_name`, `role (ENUM)`, `is_active` | Optional 1:1 to `Patient` / `Doctor`; verifies `Registration`; approves `Discharge`. |
| 2 | `Patient` (`patients`) | `id`, `patient_code (UNIQUE)`, `user_id (UNIQUE FK)`, `first_name`, `last_name`, `date_of_birth`, `phone`, `email`, `preferred_language`, `address` | 1:N to `PatientJourney`, `Appointment`, `Registration`, `Visit`, `FollowUp`, `Notification`. |
| 3 | `Department` (`departments`) | `id`, `code (UNIQUE)`, `name (UNIQUE)`, `description`, `floor_location`, `is_active` | 1:N to `Doctor` and `QueueEntry`. |
| 4 | `Doctor` (`doctors`) | `id`, `doctor_code (UNIQUE)`, `user_id (UNIQUE FK)`, `department_id (FK)`, `full_name`, `specialisation`, `is_active` | Belongs to `Department`; 1:N to `DoctorAvailability`, `Appointment`, `Visit`. |
| 5 | `DoctorAvailability` (`doctor_availabilities`) | `id`, `doctor_id (FK)`, `day_of_week (0-6)`, `start_time`, `end_time`, `slot_duration_minutes`, `is_available`, `UQ(doctor_id, day_of_week, start_time, end_time)` | Many-to-one to `Doctor`. |
| 6 | `PatientJourney` (`patient_journeys`) | `id`, `patient_id (FK)`, `current_stage (ENUM)`, `status (ENUM)`, `preferred_language` | Belongs to `Patient`; 1:N to `Appointment`, `Registration`, `Visit`. |
| 7 | `Appointment` (`appointments`) | `id`, `patient_id (FK)`, `doctor_id (FK)`, `journey_id (FK)`, `scheduled_at`, `duration_minutes`, `status (ENUM)`, `reason_for_visit`, partial unique `(doctor_id, scheduled_at) WHERE status != 'cancelled'` | Belongs to `Patient`, `Doctor`, optional `PatientJourney`; optional 1:1 to `Visit`. |
| 8 | `Registration` (`registrations`) | `id`, `patient_id (FK)`, `journey_id (FK)`, `submitted_info (JSONB)`, `verification_status (ENUM)`, `verified_by_staff_id (FK)`, `verified_at` | Belongs to `Patient`, optional `PatientJourney`, optional staff `User`. |
| 9 | `Visit` (`visits`) | `id`, `patient_id (FK)`, `appointment_id (UNIQUE FK)`, `journey_id (FK)`, `doctor_id (FK)`, `check_in_at`, `status (ENUM)` | Belongs to `Patient`, optional `Appointment`; 1:1 to `QueueEntry` & `Discharge`; 1:N to `FollowUp`. |
| 10 | `QueueEntry` (`queue_entries`) | `id`, `visit_id (UNIQUE FK)`, `department_id (FK)`, `queue_date`, `queue_number`, `ticket_code`, `status (ENUM)`, `called_at`, `UQ(department_id, queue_date, queue_number)` | 1:1 with `Visit`; belongs to `Department`. |
| 11 | `Discharge` (`discharges`) | `id`, `visit_id (UNIQUE FK)`, `discharged_at`, `approved_instructions`, `approval_status (ENUM)`, `approved_by_staff_id (FK)`, `approved_at` | 1:1 with `Visit`; optional approving staff `User`. |
| 12 | `FollowUp` (`follow_ups`) | `id`, `patient_id (FK)`, `visit_id (FK)`, `scheduled_date`, `status (ENUM)`, `notes` | Belongs to `Patient` and `Visit`; 1:N to `Notification`. |
| 13 | `Notification` (`notifications`) | `id`, `patient_id (FK)`, `follow_up_id (FK)`, `notification_type (ENUM)`, `message`, `scheduled_at`, `delivery_status (ENUM)`, `delivered_at` | Belongs to `Patient`; optionally linked to `FollowUp`. |

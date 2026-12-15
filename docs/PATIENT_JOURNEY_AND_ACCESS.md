# Patient journey, consent, and access

One authenticated conversation can span multiple episodes, each with its own visits, appointments, and open tasks. On return, the assistant summarizes only authorized open state, offers to resume a task, and asks when the facility or episode is ambiguous. A pending action never carries across patients, actor changes, or facilities.

```mermaid
flowchart LR
    A[Orient and identify] --> B[Register or link existing record]
    B --> C[Choose and confirm appointment]
    C --> D[Prepare and check in]
    D --> E[Consult and coordinate]
    E --> F[Diagnostics, pharmacy, billing]
    F --> G[Clinician-approved discharge]
    G --> H[Follow-up and next episode]
    E --> T[Assigned clinician or coordinator]
    F --> T
    T --> E
    A --> U[Emergency routing]
    E --> U
    H --> C
```

## Workflows in the conversation

| Stage and patient goal | Domain, required data, and tool | Approval, persistence, notification, and recovery |
| --- | --- | --- |
| Discovery and urgency | Front desk and coordinator. Use facility, language preference and service directory. `find_departments`, `find_doctors`, and versioned facility policy provide orientation. When there is an emergency signal, apply facility-reviewed routing before routine tools. | Patient chooses facility, language and task. Persist contact preferences or unresolved logistics only with the relevant authority. For an apparent emergency give the configured local emergency route immediately. Display handoff only after the destination acknowledges it. |
| Identity and registration | Registration verifies identity in the hospital system, resolves duplicates, and checks if a returning patient already has verified demographic data. `get_registration_status`, `prepare_registration`, `confirm_registration`. Ask for missing required fields and show their sources. | Patient reviews intake and any sharing notice. Registration staff verify or return it. Persist provenance, verification status and actor. Notify with a link to the authenticated view. Send suspected duplicates to staff review. |
| Book, reschedule, cancel or join waitlist | Scheduling. Resolve facility, practitioner, service, timezone, eligibility and slot version. Local appointment tools or contracted partner scheduling API provide availability and actual fees. Hospital policy supplies administrative rules. | Confirm exact facility, practitioner, date/time, fees if available, and action. Recheck current slot and policy, and record appointment/partner reference and status. After a timeout expose pending verification and reconcile before retry. Notify on authoritative success or closure. |
| Prepare, arrive and check in | Front desk and nursing. Use booked appointment, registration and encounter. Retrieve current facility directions, document requirements and signed patient-specific prep. `get_appointment_details`, `check_in_patient`, `get_queue_status`. | Patient confirms check-in, staff own queue advancement. Write visit and ticket once. Surface actual queue status and clearly label any modeled estimate. Route appointment mismatches to reception. |
| Ask the doctor or care team | Clinical coordinator routes a patient-approved question to the clinician/team assigned to the encounter. Minimum packet includes patient reference, encounter, question and sharing scope. Keep clinician-authored reply and internal notes in separate fields. | Patient confirms recipient and payload. Each assignment, delegation, author response, and overdue escalation is recorded. Notify when a signed patient-visible response exists. Display the signer and timestamp. Urgent pathways use the approved emergency route instead of an inbox SLA. |
| Book diagnostics and retrieve status | Diagnostics. Match authorized order, performing site, accession and appointment in EHR/LIS, using order-specific prep when available. `list_diagnostic_slots`, `book_diagnostic`, `get_diagnostic_status`, `get_released_report`. | Clinician owns orders and release. Patient confirms booking and partner disclosure. Persist partner receipt and source timestamps. Show authorized results verbatim through the secure view and offer a clinician clarification request. Reconcile missing or conflicting status with the LIS. |
| Compare pharmacy prices and coordinate dispensing | Pharmacist and approved vendor. Gather price, currency, quantity, strength, formulation, stock, fees, expiry, and vendor identity from live quote APIs. Anonymous quotes use approved product identifiers where supported. Prescription disclosure and refill status use the pharmacy/clinical system. | Patient confirms vendor, scope and any purchase/hold. Pharmacist verifies dispensing and clinician authorizes prescription/refill changes. Store quote ID, validity and receipt as separate records. Never infer an equivalent drug, guarantee availability, or reuse an expired price. Route substitutions and discrepancies to the pharmacist. |
| Review charges, coverage, claims and payment | Billing and insurer. Fetch itemized estimate vs. invoice, claim status and receipt; quote totals state fees, currency and as-of time. Use a hosted payment flow and verified callbacks. | Patient confirms disclosure to insurer and explicit payment amount/recipient. Billing owns corrections and refunds. Hold disputed totals for human review. Persist invoice/claim/payment refs and sanitize reminders. |
| Discharge and longitudinal follow-up | Clinician and care coordinator. Retrieve signed instructions, authorized medication list, lab tasks, follow-up plan and billing clearance separately. `get_discharge_instructions`, `list_followups`, `propose_followup_booking`. | Clinician approves discharge. Patient acknowledges receipt and approves scheduling. Track reminders and unresolved tasks even after the visit is closed. Keep authored instructions intact and route translation or clinical clarification to the care team. |

## Permission matrix

`R` read, `C` create, `U` update, `A` approve or sign, `D` controlled disposition. A dash denies access. Each permission below is constrained by subject, facility, active assignment, record category, and purpose. Patient-visible content and workforce-only notes are independently authorized. A role in a different facility carries no implicit access.

| Actor | Identity and consent | Scheduling and visits | Clinical orders, notes and reports | Conversation and tasks | Pharmacy and financial |
| --- | --- | --- | --- | --- | --- |
| Patient | R/C/U own self-reported fields, A grant/revoke sharing | R/C/U/A own commitments | R own released records | R/C own, A outbound request | R own quotes/invoices, A purchase/payment |
| Authorized representative | R/C/U per grant, A only if authority explicitly includes purpose | R/C/U/A within grant | R only released categories in grant | R/C granted tasks; A when delegated | R/A only when grant explicitly permits |
| Assistant service | R identity minimum | R authorized tools; C/U only as confirmed actor | R scoped released items; no signing | C draft and track under effective actor | R live scoped quote/status, C authorized command only |
| Reception and registration staff | R/C/U identity minimum, A verification for authorized registration staff | R/C/U facility assignment | — | R/C/U assigned logistics only | R administrative clearance flag |
| Doctor | R assigned demographics and consent scope | R/C/U assigned encounter workflow | R/C/U/A within credential and assignment | R/C/U/A assigned clinical request and signed answer | R relevant prescription/dispense status |
| Nurse or clinical coordinator | R assigned care context | R/C/U assigned workflow | R authorized care data, C/U permitted observations; clinician scopes determine signing | R/C/U assigned clinical coordination | R relevant status only |
| Laboratory staff | R minimum order identifiers | R/C/U diagnostic scheduling | R specific order, C/U/A result under lab role and release policy | R/C/U assigned lab task | — |
| Pharmacist | R minimum prescription identifiers | — | R authorized prescription, C/U/A dispense record | R/C/U assigned pharmacy task | R/C/U pharmacy quote and dispense status |
| Billing and insurance staff | R minimum billing identifiers and sharing scope | R relevant service/cost codes | — | R/C/U assigned billing task | R/C/U/A billing workflow under role limits |
| Hospital operations administrator | R staff/operational aggregates, U memberships via separate admin flow | R de-identified operational metrics | — | R aggregate workload | R aggregate metrics |
| IT administrator | R technical metadata, U system controls | — | — | R scrubbed telemetry | — |
| Privacy and records officer | R consent and access history under case scope, D approved expiry/erasure | D only through governed retention workflow | D per legal hold and records policy | D via reviewed retention job | D per records policy |
| Partner connector | R minimum mapped identity with purpose grant | R/C/U scoped API operations | R/C/U contract-bound data categories | R/C signed delivery metadata only | R/C/U authorized vendor contract scopes |

Grant practitioner scheduling privileges through a separately verified facility appointment and credential record. Scheduling staff can maintain a facility roster, clinic hours, service locations, leave and coverage in their assigned scope. Changes that replace a clinician, move a booked visit or reroute an assigned task must create an operational event and notify affected patients. The assistant can present alternatives and coordinate a patient-approved change. Credential review, clinical delegation and schedule overrides remain accountable staff actions.

Consent is a versioned record scoped to subject, recipient, purpose, data categories, and validity window. Login, microphone permission, conversation participation, clinical consent, representative authority, and approval of an individual transaction are distinct. Resolve the effective actor on the server, authorize before fetching or sending data, and evaluate again at execution and retry. Revocation blocks new uses and closes live streams. Already accepted partner operations enter reconciliation and any supported withdrawal process.

Record permitted and denied sensitive reads, writes, delegation, access overrides, sharing and revocations with actor and effective patient, facility, permitted operation, resource reference, decision, purpose, policy version, time and correlation ID. Keep content out of audit entries. Emergency override belongs to designated humans with reason, short expiry and review, never to the assistant.

# Voice-first patient coordination implementation plan

**Goal** Build one patient-facing conversation that coordinates authorized hospital work from inquiry through follow-up.

**Architecture** Keep the FastAPI/SQLAlchemy monolith, patient and staff React portals, and bounded LangGraph turns. Add one authorization and receipt boundary for each sensitive action and durable workers for partner commands. See the [specification](../../VOICE_COORDINATION_ARCHITECTURE.md).

## Scope and sequence

| Milestone | Current gap and risk | Build and acceptance criteria |
| --- | --- | --- |
| 0. Consented voice | Patient voice can reach processing without a versioned receipt. A fallback route can speak through a device-selected provider and uncertain text can enter the agent. High privacy and action risk, moderate effort. | Store account-scoped consent events for the disclosed voice path. Guard STT/TTS and combined turns. Wire approval and revocation into the existing chat. Keep untrusted transcripts out of the agent and preserve text fallback. Test provider non-invocation, audio fallback, stale consent and isolation. |
| 1. Policy and local scheduling | Role gates and conversation ownership exist, while facility membership, assignment, delegation and common write idempotency are absent. High risk, high effort. | Introduce a deny-by-default facility and purpose policy across reads and writes. Move action execution to one canonical approval transaction, with scoped action ID, conflict handling, auditable effects and repeatable return of successful receipts. Remove agent-derived registration consent. Validate older proposals, dual requests and real PostgreSQL locks. |
| 2. Live voice and continuity | Complete-clip voice already works in local tests. There is no streaming, VAD or reconnect. Moderate risk, high effort. | Add short-lived WebRTC enrollment, interim captions, turn deduplication and interruption, retaining the same backend write authority. Measure latency across accent/noise fixtures and exercise revoked consent, silence, reconnect, timeouts and browser permissions. Launch with a reviewed, contracted provider. |
| 3. Staff and clinician communication | No assigned inbox or signed patient-visible reply. Clinical role gates need tighter records policy. High risk, high effort. | Add task store, assigned inbox, escalation clocks, scoped clinician response and notifications. Test patient visibility, internal notes, clinician assignment, temporary delegation and signed edits. Validate clinical escalation with hospital staff. |
| 4. External scheduling, diagnostics, pharmacy and billing | No verified vendor adapters, quotes or command reconciliation. Requires contracts, sandbox credentials and reviewed data flows. High risk, high effort. | Stabilize outbox, status receipts and reconciliation. Onboard one read-only vendor per domain first. Introduce commands individually with field-by-field consent, provider idempotency and sandbox plus supervised pilot evidence. Test stale quote, duplicate webhook, expiry, network uncertainty, race, changed price and mismatched patient. |
| 5. Discharge and longitudinal care | Existing records and reminders need clinician-only authorization, verified authorship and longitudinal tasks. High risk, moderate effort after policy and integrations. | Deliver source-attributed instructions and consolidated open work. Validate clinician signing, full source fidelity, expired records, missed tasks, revisits, and patient/caregiver notifications. |
| 6. Release review and controlled rollout | No hospital integration or production assurance evidence. High risk, operationally dependent. | Complete jurisdiction and clinical review, retention controls, isolation tests, threat model, audit/recovery exercises, provider and partner sign-off, service objectives and supervised deployment. Establish operator escalation, a per-facility kill switch, rollback and incident response. |

## Milestone 0 execution

- [x] Add a voice consent event model in `backend/app/modules/ai_assistant/voice/consent.py`, import it through the DB registry, and add an Alembic revision after `f1b2c3d4e5a6`. Store user ID, displayed notice, notice fingerprint, decision and UTC creation time. Do not populate historical consent.
- [x] Add `GET` and `PUT /assistant/voice/consent` to the existing assistant router. The typed response returns `notice_id`, `notice` and `granted`. The update accepts `notice_id` and a strict boolean `granted`. Granting a stale notice must return 409. Require patient authentication and check consent on all public speech entry points before invoking a provider. Voice permission covers the disclosed speech and voice-turn pipeline, and does not confer transaction or third-party disclosure authority.
- [x] Retain the existing ownership check before STT. Update `process_voice_turn` so transcripts flagged by STT are returned for correction without invoking the agent. Re-check consent before the combined pipeline initiates downstream processing after STT. Keep audio and transcripts out of the receipt.
- [x] Add API types and use the server notice in `AssistantChatPage.tsx`. Request microphone permission only after an explicit opt-in. Allow revocation from voice settings. Stop recording or playback on mode exit and remove browser TTS fallback. Show uncertain transcripts for editing and preserve text chat.
- [x] Exercise unconsented, granted, revoked, stale and other-account requests in the voice integration tests. Validate the migration on local SQLite, run the backend suite, then run the frontend tests and production build. The local verification passed 42 backend and 5 frontend tests. The app served the frontend, reported SQLite connected, and rejected an anonymous voice-consent request. PostgreSQL, browser audio hardware and live provider tests are pilot gates.

## Milestone 1b execution (backend booking safety and realtime voice session)

- [x] Seed hospital reference data: `python -m app.scripts.seed_directory` (idempotent; 6 departments, 9 doctors, Mon-Sat 09:00-12:00 and 14:00-17:00 in 30-minute slots).
- [x] Booking safety in `agent/graph.py`: list and persist multiple matching doctors and resolve "the second one"/surname; read back doctor, date and time and ask for an explicit yes; only clear yes/confirm replies confirm (`policies.py`), a different time replaces the pending proposal; stale slots are explained with fresh offers; repeated confirmation books once; success text is built from the backend result and is never LLM-rewritten for booking intents.
- [x] Understanding fixes found by the live Azure run: weekday dates ("next Monday"), spoken ordinals, "p.m." forms, "Dr. Rao" matching "Dr. Ananya Rao", and "I need a cardiologist appointment" treated as booking.
- [x] The booking creates the journey, binds it to the conversation and sets stage APPOINTMENT (was "Stage: None" and a new conversation on resume).
- [x] `WorkflowEvent` and `workflow_events` on `ChatMessageRead`, derived from persisted intent, tool results and proposal status. BOOK/RESCHEDULE proposal payloads include `doctor_name`, `scheduled_at` (UTC ISO) and `department`.
- [x] `POST /assistant/voice/realtime-session`, `VOICE_PROVIDER=azure_realtime`, `AZURE_OPENAI_REALTIME_DEPLOYMENT`, plain-language consent notice (revision 2). Tests force mock providers regardless of `.env`.
- [x] Decision record: [AGENT_ARCHITECTURE_DECISION.md](../../AGENT_ARCHITECTURE_DECISION.md).
- [x] Time model: slots and `appointments.scheduled_at` are real UTC instants derived from hospital-local windows (`core/hospital_time.py`, `AGENT_TIMEZONE`). Labels, read-backs and the frontend (`lib/hospitalTime.ts`) render hospital time. Previously wall clock carried a UTC marker, so an IST browser showed the 09:00 slot as "2:30 PM".
- [x] `offered_slots` on assistant messages: the slot buttons are exactly the slots the agent read out.
- [x] Sign-up creates the minimal patient profile in the same transaction (new accounts previously could not use the assistant). A patient's `POST /patients` completes it.
- [x] Tool-grounded replies (find doctor, appointment status, queue) skip the LLM rewrite. The rewrite prompt forbids deflecting bookable tasks to staff and keeps replies speakable.
- [x] Frontend: React 19 and Astryx 0.7.25 (AppShell, SideNav, Button, TextArea, Dialog, Banner, Spinner, Badge, Collapsible). The assistant has one text box and one Talk button, consent dialog on first use, per-message workflow steps, a booking confirmation card, and WebRTC voice (`assistant/useRealtimeVoice.ts`). Developer copy is removed from patient pages.
- [x] Live verification (synthetic patient, dev-DB copy, Azure): typed booking, and a booking relayed through the app's WebRTC session to Azure `gpt-realtime` (session 200, SDP 201, tool call, verbatim spoken reply). "3 PM sounds good" did not book. "Yes, book it" booked 09:30Z (3:00 PM IST), journey stage APPOINTMENT.
- [ ] Not done: a real microphone run (verification injected text utterances into the live data channel with a silent synthetic track), past-slot filtering, moving chat and card confirmations onto one transaction, a per-turn streaming progress channel (steps appear when the turn completes), and bundle splitting (Astryx CSS adds about 360 kB).

## Phase 11 execution (full-service voice assistant, care relay and admin console)

The interface contract is [PHASE_11_CONTRACT.md](../../PHASE_11_CONTRACT.md).

- [x] Agent routing: the classifier returns enumerated `AgentIntent` values, and the default is conversational guidance rather than FAQ search. The new intents are registration, consult request, symptom triage, capabilities, small talk, care-team messaging (send, read and reply), lab results, prescriptions and refills, and bills and billing questions. Red flags are checked first, writes need a read-back plus an explicit yes, and registration also needs the patient's own consent statement.
- [x] Knowledge: 12 topic folders (`backend/data/knowledge_base/<topic>/`), whole-topic grounding through `get_hospital_knowledge`, and hybrid lexical plus embedding retrieval. Locations come from the database, and the knowledge text matches the seeded blocks.
- [x] Care coordination: `care_tasks` and messages with role queues (doctor, nursing, pharmacy, lab, billing, front desk), internal notes, escalation after 4 hours, and patient notifications. Lab orders and results are visible to patients only once released, prescriptions support refills, and invoices are paid at the counter.
- [x] Directory and admin: doctor profiles (bio, conditions, modes, fee, room), 20 departments and 33 doctors. There are staff accounts for every role, an admin API with audit events, and a knowledge-base editor.
- [x] Frontend: a brand palette and type scale on Astryx tokens, with grouped, role-filtered navigation. New patient pages are Messages, Test results, Prescriptions and Bills. New staff pages are Inbox, Lab, Pharmacy, Billing and the Administration console (dashboard, directory, people, knowledge base, audit log, system).
- [x] Voice: semantic turn detection (`semantic_vad`, low eagerness), so "I have… wait…" is not split into separate turns.
- [x] Fixed: the notification scheduler swallowed cancellation, which hung reloads and shutdown.
- [x] Verified on the live stack (Azure): the user's failing transcript now gets correct replies. Consult request reached the doctor's inbox, the doctor replied, and the assistant relayed the reply without exposing the internal note. Results, bills, refill and registration were completed in the A2 replay. 203 backend and 40 frontend tests pass.
- [ ] Not done:
  - **Video provider:** none chosen, so `meeting_url` is entered manually by staff.
  - **Online payment:** no gateway.
  - **Staff notifications:** none outside the inbox.
  - **Delegated representatives:** registering someone else is not supported.
  - **Patient search for service roles:** none.
  - **Pending lab orders:** not exposed to patients, so preparation instructions never show.
  - **Voice tests:** the new flows have not been tested with recorded audio.

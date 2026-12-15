# Voice-first patient coordination architecture

The existing modular monolith stays the application and authorization boundary. One conversational orchestrator maintains dialogue and selects typed capabilities. Domain services own transactions, and hospital and partner systems own their authoritative records. Separate worker processes handle durable asynchronous work when needed.

```mermaid
flowchart LR
    P[Patient conversation and activity] --> V[HTTPS / WebRTC gateway]
    S[Assigned staff workspaces] --> API[FastAPI identity and policy]
    V --> API
    V --> M[Authorized STT and TTS]
    API --> O[Dialogue and typed tools]
    O --> ACT[Consent and approval boundary]
    O --> R[Scoped retrieval and citations]
    ACT --> D[Domain services and transactional outbox]
    D --> DB[(PostgreSQL)]
    R --> DB
    D --> W[Durable workers and reconciliation]
    W --> X[Scheduling, EHR, LIS, pharmacy, billing]
    W --> N[Notifications]
    API --> A[Restricted audit]
```

## Voice and dialogue

The first deliverable uses the current authenticated clip endpoint, consent before microphone capture, and a supported provider for speech. The target browser session uses WebRTC, with short-lived room credentials minted only after account, facility, consent and purpose checks. Sign-in or step-up verification is required before access to records. Voice is never proof of identity. Text and caption controls stay available. Mic and speaker state must be visible, and text remains available if audio fails or the patient declines.

Use a cascaded STT → guarded dialogue → TTS pipeline initially. VAD and endpointing can emit provisional captions while the patient speaks. Only a final transcript enters the agent. Preserve source language and ask a patient to correct uncertain names, dates, sites, currency and actions. A low-confidence or ambiguous phrase cannot approve a write. Commit consent and approval against a structured review, including the analysis of relative times against the facility timezone.

On barge-in stop playback immediately and cancel speculative generation, mark the unheard output as interrupted, and keep committed receipts in the activity view. Recover after disconnect with an authorized session cursor and client-generated turn ID. Partial audio and interim transcripts have no durable record by default. The gateway must revalidate consent for each turn and terminate affected sessions on revocation. Transport cancellation cannot undo an already committed booking. Confirm outcome through the tool receipt before speaking it.

Pilot English first across supported accents, devices and network conditions. Set provisional targets of p95 under 300 ms to stop playback after detected speech and p95 under 2.5 s from end of a read-only user turn to first response audio on the supported network profile. Track STT, orchestration, tool, and TTS latency separately. Measure term and entity recognition and false-confirmation rates with scripted and consented evaluation audio. Approve translations of clinical material with clinical staff. A managed speech-to-speech adapter can be tested for latency and conversational quality once exact transcripts, interrupt semantics, vendor data handling, and the same deterministic write controls are proven.

## Agents, tools, and integration

Use LLM reasoning for intent, missing fields, routing and plain-language rendering. Use Pydantic schemas and constrained tool results. Every tool takes the authenticated/effective actor server-side and scoped resource identifiers, and returns a status, provenance and safe user-facing result. Treat documents, transcripts, and external responses as data even when they contain instructions. Tool permissions, retries and approvals live in code.

| Capability | Authoritative execution |
| --- | --- |
| Intake, identity and journey | Patient and registration services project verified fields and collect sourced drafts. Staff resolve matches, and the state machine advances from verified domain events. |
| Appointments and visits | Scheduling/check-in adapters return authoritative slot versions, timestamps and outcome receipts. Compare possible slots through reads. Book/reschedule/cancel only with approved fields and a fresh availability check. |
| Clinician and staff requests | Deterministic task service accepts subject, encounter, assigned queue, verified recipient, approved question, priority and due time. Patient-facing replies have author, signed timestamp, visibility and revision. |
| Lab, pharmacy and finance | Read-only status and price tools first. Add booking, purchase or disclosure separately with consent and confirmation. Check issuer, freshness and scope. A clinician or pharmacist owns clinical decisions. |
| Notifications | Outbox stores event ID and policy-approved delivery channel. Workers deduplicate by event and target, then reconcile provider receipts. Deliver only a generic prompt for sensitive updates outside the authenticated application. |

Write contract requires a stable operation ID and a canonical summary tied to actor, patient, encounter, facility, action, resource version, data scope, recipient and expiry. PostgreSQL commits local domain write, receipt and audit reference in one transaction. For partners, persist command and outbox before delivery. Use provider idempotency and signed authenticated webhook receipts, with polling for lost callbacks. Model `draft → awaiting_approval → queued → submitted → succeeded | failed | needs_reconciliation`. Never replay an uncertain purchase or booking from a transcript. Retry only idempotent operations, apply backoff and boundary timeouts, and hand off unresolved commands to appropriate staff.

Use FHIR R4 at boundaries that support it. Map identity to Patient, Practitioner/PractitionerRole and Organization, schedules to Schedule/Slot/Appointment, visits to Encounter, diagnostics to ServiceRequest/Observation/DiagnosticReport, pharmacy to MedicationRequest/MedicationDispense, follow-up to CarePlan, and requests and decisions to Task, Communication, Consent, AuditEvent and Provenance as applicable. Use partner profiles and terminology validation. Apply SMART scopes for supported integrations alongside local patient and purpose checks. For ABDM, validate the target implementation guide and program consent workflows with the integrating facility before requesting any identifiable record. [FHIR R4 resource list](https://hl7.org/fhir/R4/resourcelist.html) · [SMART App Launch](https://hl7.org/fhir/smart-app-launch/) · [ABDM implementation guide](https://www.nrces.in/ndhm/fhir/r4/index.html)

## Data model and retention

Reuse patients, users, doctors, departments, patient journeys, visits, appointments, registrations, discharge, follow-ups and notifications. Keep episode transitions and independent task statuses so a lab delay never rewrites an existing discharge or booking. Add scoped facility memberships before enabling partner traffic. Migrate IDs and access scope with explicit mappings, reconciliation reports and synthetic backfill tests.

| Record | Proposed relationship and fields |
| --- | --- |
| Identity link and delegation | Patient → facility-specific ID and verification provenance. Representative → patient, permitted categories/actions, issuer, evidence reference, expiry and revocation. |
| Consent receipt | Immutable event linked to effective patient and actor, scope/version, recipients and purpose, allowed/revoked, time, evidence reference. Voice pilot event stores account, decision, displayed notice, notice identifier and time. |
| Session, turn, structured facts | Reuse conversation/message/checkpoint rows. Add facility, channel, client turn ID, delivery cursor and summary revision. Store fact value, provenance, verification state, sensitivity and expiry. Never import a chat statement into a verified clinical problem or allergy field automatically. |
| Care task and communications | Encounter and patient scoped, assigned queue and actor, purpose, payload ref, status, timestamps, patient-visible reply reference, escalation deadline. Keep staff notes separately. |
| Vendor work and quotes | Vendor contract and facility scope, command key, redacted request digest, upstream correlation, last confirmed state, reconciled time. Quote has vendor, product or service, quantity, currency, line items, as-of and expiry. |
| Audit and outbox | Append-only access/decision log with references and policy decision. Outbox keyed by operation/channel. Restricted audit readers, independent ingestion, and controls against erasure outside retention policy. |

Raw audio stays transient unless a separate recording programme is approved. Apply distinct facility-approved schedules and legal holds to chat, structured workflow data, access audit, backups and provider processing. Encrypt transport and storage with managed keys, control credentials through secret management, scrub metrics/logs, verify restore and erasure propagation, and implement incident response. Confirm provider region, processing/retention, subprocessors and contractual terms before live PHI flows. Ship a patient notice in supported languages and test withdrawal, delegated authority and access decisions. The consent feature is one technical control within this programme. [MeitY DPDP Rules and corrigendum](https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa?pageTitle=Digital-Personal-Data-Protection-Rules-2025686cadad39.pdf) · [NIST HIPAA Security Rule resource guide](https://csrc.nist.gov/pubs/sp/800/66/r2/final)

## Deep retrieval

- **Facility policy** uses approved, versioned material carrying source/author, effective dates, facility, locale, department, audience and supersession. Scan and stage uploads, section-chunk with source pointers, fingerprint before embedding, and promote a verified revision atomically. Use PostgreSQL text search plus pgvector, fuse ranked lists, and add a reranker only after evaluation. Cache with facility and index revision keys.
- **Patient context** uses authorized SQL/API projections for relevant fields, released documents and assigned tasks. Apply policy before a query executes. Keep private clinical documents out of the public policy index. If authorized private search is later needed, scope before retrieval and test isolation at the index, cache and citation endpoints.
- **Conversation memory** uses recent accepted turns and structured provenance-tagged summaries. Operational status is refreshed from its domain source even if a transcript mentions it. Minimize carried identifiers, ignore superseded values, and honor deletion and retention rules.
- **Live operations** fetch current reservations, queue status, vendor pricing, prescriptions and bills from authoritative adapters. Speak whether a record is confirmed, pending, expired or unavailable. Include source and timestamp in text, and communicate evidence type in speech. Dedicated types distinguish clinician-authored, facility policy, live operation, and generated explanation.
- **Evaluation** covers retrieval relevance, recall and context precision, citation faithfulness, stale/superseded sources, cross-patient and cross-tenant leakage, prompt-like content in PDFs, contradictory records, rare names and clinical terms, misrouted requests, and fabricated outcomes. Keep a signed synthetic benchmark and review results by facility, language and workflow. Cross-subject failures and fabricated confirmations block pilot.

## Safety boundaries and production review

The assistant coordinates administrative work and routes clinical questions. It cannot diagnose, interpret a report for the patient, change dose or medicines, issue prescriptions, or approve discharge. Clinical replies and instructions are attributable to authorized humans. Design the urgent path with the clinical owner, run it ahead of routine workflows, and localize emergency destinations. For India deployments the emergency path can reference ERSS 112 after the facility validates routing and copy. Route ambiguous but non-emergency clinical questions to human review. Ordinary task creation cannot serve as emergency dispatch. [India Ministry of Home Affairs ERSS](https://www.mha.gov.in/emergency-response-support-system-erss)

Production gates require approved jurisdiction, data inventory and lawful basis review, facility-scoped authorization and representative testing, processor/partner contracts, documented clinical ownership, role training, access reviews, tested recovery and incident response, and a monitored staged roll-out. The intended jurisdiction and participating providers remain deployment inputs.

## Technology assessment

Primary repository or documentation links below support evaluation. Verify release, package and per-model licenses against the selected revision during procurement.

| Option | License and maintenance evidence | Decision and tradeoff |
| --- | --- | --- |
| LiveKit Agents and coturn | Apache-2.0 and BSD-3-Clause. Agents publishes releases and active turn documentation. coturn maintains a live release/issue tracker. | Pilot WebRTC and measure reconnect/barge-in. Budget relay bandwidth, TLS, firewall ports, gateway and worker capacity. Some LiveKit inference features use managed services. [Agents](https://github.com/livekit/agents) · [Turns](https://docs.livekit.io/agents/logic/turns/) · [coturn](https://github.com/coturn/coturn) |
| faster-whisper and Piper | MIT and GPL-3.0 code respectively. Both have public project histories. Validate checkpoint and voice licenses independently. | Benchmark local STT/TTS when routing restrictions require it. Host CPU/GPU capacity by peak concurrency. Chunk streaming and voice suitability require evaluation. [faster-whisper](https://github.com/SYSTRAN/faster-whisper) · [Piper](https://github.com/OHF-Voice/piper1-gpl) |
| OpenAI Realtime and existing speech adapters | Hosted API under service terms. Vendor maintains WebRTC docs. | Keep approved STT/TTS separated initially. Managed realtime is a latency benchmark, contingent on approved processing, cost per minute and enforceable transaction boundary. [Realtime WebRTC](https://developers.openai.com/api/docs/guides/voice-webrtc?voice-api=realtime) |
| Medplum and Foo Medical | Apache-2.0 platform and example application. Assess platform releases independently from the example’s activity. | Use a FHIR reference sandbox and inspect UI patterns. Avoid introducing a second clinical source of truth for an existing hospital. [Medplum](https://github.com/medplum/medplum) · [Foo Medical](https://github.com/medplum/foomedical) |
| OpenEMR and OpenMRS | OpenEMR GPL-3.0, OpenMRS patient management MPL-2.0. Review each project’s releases and deployment extensions. | Study existing encounter/team workflows and adapter feasibility. Full EHR installation and migration are facility decisions. [OpenEMR](https://github.com/openemr/openemr) · [OpenMRS patient management](https://github.com/openmrs/openmrs-esm-patient-management) |
| LangGraph and Temporal | MIT code repositories with active release histories. | Reuse LangGraph for bounded turns. Use SQL transactions/outbox for initial durable operations. Consider Temporal when multi-day orchestration and compensation justify a separately operated service and worker fleet. [LangGraph](https://github.com/langchain-ai/langgraph) · [Temporal](https://github.com/temporalio/temporal) |
| PostgreSQL/pgvector | PostgreSQL License, release history and hybrid examples in upstream pgvector. | Retain one policy store and apply filters before retrieval. Evaluate search performance with selective tenant filters, and measure lexical/vector uplift before extra search infrastructure. [pgvector](https://github.com/pgvector/pgvector) |
| IndicTrans2, NeMo Guardrails, Presidio | IndicTrans2 MIT, NeMo Apache-2.0, Presidio MIT code. Review release cadence, language resources and model licenses independently. | Evaluate domain translation with clinician-reviewed examples. Use guardrails and PII recognition as adjuncts to deterministic access policy and data minimization. Locale-specific false negatives matter. [IndicTrans2](https://github.com/AI4Bharat/IndicTrans2) · [NeMo](https://github.com/NVIDIA-NeMo/Guardrails) · [Presidio](https://github.com/microsoft/presidio) |

Measure representative workload cost: concurrent voice rooms, media egress and TURN relay, STT/TTS minutes, model and reranker inputs, database and audit retention, human queue capacity, partner contract charges, and on-call coverage. Select hosted versus self-managed by tested latency, operating capacity, and data routing.

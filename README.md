<div align="center">

# Agentic Voice Patient Journey Assistant

**A voice-first, agentic AI concierge for the whole hospital journey: find the right doctor, book, register, message the care team, read results, collect prescriptions and settle bills, by talking.**

FastAPI · LangGraph · Azure OpenAI Realtime (WebRTC) · React 19 · Tailwind · Astryx

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-agent%20graph-1C3C3C)
![Azure OpenAI](https://img.shields.io/badge/Azure%20OpenAI-gpt--realtime%20%7C%20gpt--4.1--mini-0078D4?logo=microsoftazure&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![Tests](https://img.shields.io/badge/tests-backend%20%2B%20frontend%20passing-success)

</div>

---

## Why this exists

Hospital visits are a maze of counters: reception, OPD, lab, pharmacy, billing. Patients repeat themselves, wait on hold, and leave without knowing what their reports say or where to go next.

This platform puts **one conversational agent** in front of all of it. A patient presses **Talk** and speaks naturally, in English or an Indian language. The agent understands the request, plans, calls hospital systems through typed tools, **reads every action back and waits for an explicit yes** before writing anything, and shows each step it took on screen.

Staff never lose control: doctors, nurses, pharmacy, lab and billing work from their own role-filtered queues, and the agent relays their replies to the patient by voice, never leaking internal notes.

---

## Screenshots

| Voice agent: symptom triage → slot search → confirm before booking | Results card with branded PDF download |
|---|---|
| ![Triage and booking confirmation](docs/screenshots/02-triage-and-confirm-booking.png) | ![Results card](docs/screenshots/03-results-card-pdf.png) |

| Two-way care-team relay through the agent | Staff care inbox (patient-visible vs internal notes) |
|---|---|
| ![Care team relay](docs/screenshots/04-care-team-relay.png) | ![Staff inbox](docs/screenshots/07-staff-care-inbox.png) |

| Prescriptions with refill requests | Bills & payments |
|---|---|
| ![Prescriptions](docs/screenshots/05-prescriptions.png) | ![Bills](docs/screenshots/06-bills.png) |

| Admin dashboard | Doctor & department directory |
|---|---|
| ![Admin dashboard](docs/screenshots/08-admin-dashboard.png) | ![Directory](docs/screenshots/09-admin-directory.png) |

| Topic-organised knowledge base (live re-index) | Generated lab report PDF |
|---|---|
| ![Knowledge base](docs/screenshots/10-admin-knowledge-base.png) | ![PDF report](docs/screenshots/11-pdf-lab-report.png) |

| Agent traces: every turn's intent, tools, latency and outcome (no message text stored) |
|---|
| ![Agent traces](docs/screenshots/12-admin-agent-traces.png) |

<details>
<summary>Landing page</summary>

![Landing](docs/screenshots/01-landing.png)

</details>

> All people, records and values in the screenshots are synthetic demo data.

---

## Core capabilities

### 🎙️ Full voice, end to end
- **One Talk button.** Azure OpenAI `gpt-realtime` over **WebRTC** (ephemeral client secret minted by the backend; no key in the browser).
- The realtime model is a **relay, not the brain**: it calls a single tool, `patient_agent_turn(utterance)`, and reads the agent's answer verbatim. Every decision, tool call and safety rule lives in the backend agent, so voice and text behave identically.
- **Semantic VAD** turn detection, barge-in handling, and a transcript queue that joins a thought split by a pause instead of answering half a sentence.
- Fillers ("umm… wait…") get *"Take your time"* and the open question repeated, not an error.

### 🧠 Agentic workflow, fully transparent
- **LangGraph** state machine: `understand → plan → execute_tool → observe → respond`, with checkpointed conversation memory.
- 29 intents, 30+ typed tools (appointments, doctors, triage, registration, queue, discharge, follow-ups, care tasks, lab, pharmacy, billing, knowledge).
- Every turn renders a live **step list** ("Understood: book an appointment → Found 12 open slots → Checked the slot is open → Waiting for your confirmation").
- **Layered system prompts** (identity, safety, hospital facts, patient context, active flow) and an LLM classifier upgrades deterministic intent routing.

### ✅ Never acts without a clear "yes"
- Booking, cancelling, rescheduling, registration, consult requests, messages, replies and refills are **proposals** first: read back, shown as a card, executed only on an unambiguous confirmation.
- Registration additionally requires a spoken consent statement. Ambiguous or low-confidence speech never confirms a write. Repeated "yes" never double-books (idempotent execution).

### 🩺 Symptom → specialist
- "I have knee pain" → **Orthopedics, Dr. Suresh Iyer, 21 years, OPD Block B Room 112**, with an offer to check open times or set up a video consult.
- Keyword triage over department symptom vocabularies and doctor "conditions treated"; it routes, it **never diagnoses**.
- **Emergency red flags** (chest pain, stroke signs, self-harm) are answered first with emergency guidance, before any workflow.

### 🤝 Two-way care coordination
- Patients reach the **doctor, nursing, pharmacy, lab, billing or front desk** by voice; each lands in that team's queue.
- Staff reply as **patient-visible** or **internal note**; the agent announces new replies and reads them aloud, and internal notes never surface.
- Overdue requests **escalate after 4 hours**. Video consults get an auto-generated meeting room (Jitsi, configurable).

### 📄 Records you can hold
- Released lab results, prescriptions, invoices and **appointment slips** appear as **structured cards** in chat, with flagged values highlighted. Ask for several at once ("my report and prescription", "all my documents") and every card comes back together.
- **Download PDF** produces a branded, A4 executive document (hospital mark, patient block, styled tables, dated footer), generated server-side from actor-scoped data. Unreleased results are never exposed.

### 🔎 Traceability & observability
- Every agent turn is recorded as a **trace**: channel (voice/text), language, intent, open flow, each tool with its outcome, latency and result (answered, awaiting confirmation, executed, safety). Message text and record contents are never stored in traces.
- Admin **Agent traces** console with 24-hour KPIs (turns, voice share, average and p95 latency, tool failure rate) and filters; one structured `agent_turn` log line per turn.

### 🌐 Multilingual
- English, Hindi, Kannada, Bengali (plus Spanish): Azure OpenAI translation normalises speech-to-text input and localises replies, with a translation safety validator that preserves numbers, times and names.

### 📚 Hospital knowledge base
- 12 topic folders (about, appointments, billing & insurance, departments, discharge, emergency, facilities & visiting, lab & diagnostics, nursing, patient rights, pharmacy, registration & records).
- **Hybrid retrieval** (embeddings + BM25-style lexical), content-hash re-ingestion, editable live from the admin console.

### 🏥 Staff & admin console
- Role-filtered navigation for receptionist, nurse, doctor, pharmacist, lab technician, billing and admin.
- Admin: KPIs and charts, doctor/department directory with schedules, people management, knowledge editor, **audit log**, system & data view.

---

## How a voice turn flows

```mermaid
sequenceDiagram
    autonumber
    participant P as Patient (browser mic)
    participant RT as Azure gpt-realtime (WebRTC)
    participant FE as React app
    participant API as FastAPI
    participant AG as LangGraph agent
    participant DB as Hospital data

    P->>RT: speech
    RT->>RT: semantic VAD + whisper transcription
    RT->>FE: function_call patient_agent_turn(utterance)
    FE->>API: POST /assistant/conversations/{id}/messages
    API->>AG: run_turn (translate → understand → plan)
    AG->>DB: typed tool calls (search, slots, records…)
    AG-->>API: reply + workflow steps + proposal card
    API-->>FE: assistant message
    FE->>RT: function_call_output + "read exactly"
    RT-->>P: spoken reply
    Note over P,AG: Writes run only after the patient says yes to the read-back
```

## Agent graph

```mermaid
flowchart LR
    U[understand<br/>intent + entities<br/>red-flag check] --> PL[plan]
    PL -->|needs data| T[execute_tool]
    T --> O[observe]
    O --> PL
    PL -->|write requested| PR[proposal<br/>read-back]
    PR -->|explicit yes| T
    PL --> R[respond<br/>guardrails + translation]
    O --> R
```

## System architecture

```mermaid
flowchart TB
    subgraph Client
      PP[Patient portal<br/>Talk + chat + cards]
      SC[Staff console<br/>role-filtered]
    end
    subgraph Backend[FastAPI modular monolith]
      AS[ai_assistant<br/>orchestrator · voice · translation · guardrails]
      AGT[agent<br/>LangGraph · care flows · triage · tools]
      MOD[appointments · doctors · departments · registrations<br/>queue · visits · discharge · follow-ups]
      CARE[care · lab · pharmacy · billing · documents]
      KB[rag<br/>topics · hybrid retrieval]
      ADM[admin · audit]
    end
    AZ[(Azure OpenAI<br/>gpt-realtime · gpt-4.1-mini · whisper)]
    DB[(PostgreSQL / SQLite<br/>SQLAlchemy 2 + Alembic)]
    PP <--> AS
    SC <--> CARE
    SC <--> ADM
    AS --> AGT --> MOD & CARE & KB
    AS <--> AZ
    MOD & CARE & KB & ADM --> DB
```

---

## Tech stack

| Layer | Technology |
|---|---|
| Agent | LangGraph state graph, typed tool registry with permission policy, approval manager |
| LLM / voice | Azure OpenAI `gpt-realtime` (WebRTC, GA client secrets), `gpt-4.1-mini` chat, `whisper-1` transcription; pluggable OpenAI / Gemini / mock providers |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, ReportLab (PDF), JWT + Argon2 |
| Data | PostgreSQL (pgvector-ready) or SQLite for local dev |
| Frontend | React 19, TypeScript, Vite 6, Tailwind 3.4, Astryx design system (StyleX), lazy routes |
| Quality | pytest (unit + integration), Vitest + Testing Library, Ruff |

---

## Project structure

```text
.
├── backend/
│   ├── app/
│   │   ├── agent/            # LangGraph graph, care flows, triage, intents, tools/
│   │   ├── modules/          # ai_assistant, appointments, care, lab, pharmacy, billing,
│   │   │                     # documents, rag, admin, doctors, departments, journeys, …
│   │   ├── core/             # config, security, hospital time (Asia/Kolkata)
│   │   └── scripts/          # seed_directory, seed_staff, seed_care
│   ├── alembic/              # migrations
│   ├── data/knowledge_base/  # 12 topic folders of hospital knowledge
│   └── tests/                # unit + integration
├── frontend/src/
│   ├── features/patient/     # assistant (voice, steps, record cards), records, journey
│   ├── features/staff/       # inbox, lab, pharmacy, billing, admin console
│   └── components/           # design-system primitives, charts
└── docs/                     # architecture, voice coordination, journey & access, contracts
```

---

## Quick start (Windows PowerShell)

**Prerequisites:** Python 3.12+, Node.js 20+, an Azure OpenAI resource (chat + realtime deployments) for live voice. Without Azure, set `LLM_PROVIDER=mock` to run text-only.

```powershell
Copy-Item .env.example .env   # fill in Azure endpoint, key and deployment names
```

**Backend** (`http://127.0.0.1:8000`, Swagger at `/docs`)

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m alembic upgrade head
python -m app.scripts.seed_directory   # departments, doctors, schedules, rooms, and room embeddings
python -m app.scripts.seed_staff       # staff logins -> seed_credentials.local.txt (git-ignored)
python -m uvicorn app.main:app --reload --reload-dir app --port 8000
```

**Frontend** (`http://localhost:5173`)

```powershell
Set-Location frontend
npm install
npm run dev
```

Sign up as a patient at `/login`, or sign in as staff at `/staff/login` with an account from `backend/seed_credentials.local.txt`.

Open `/hospital-map` to explore the demo campus, search for doctors or rooms, and check open appointment times. The map and the assistant use the same seeded SQL room directory. Try `/hospital-map?room=A-204` for Dr. Ananya Rao’s room or ask the assistant “Where is room 310?” to see how it distinguishes rooms across blocks.

### Key configuration

| Variable | Purpose |
|---|---|
| `LLM_PROVIDER` | `azure_openai` · `openai` · `gemini` · `mock` |
| `AZURE_OPENAI_ENDPOINT` / `AZURE_OPENAI_API_KEY` / `AZURE_OPENAI_DEPLOYMENT` | chat model (e.g. `gpt-4.1-mini`) |
| `VOICE_PROVIDER`, `AZURE_OPENAI_REALTIME_DEPLOYMENT` | realtime voice (`gpt-realtime`) |
| `TRANSLATION_PROVIDER` | `azure_openai` for live multilingual, `mock` for offline tests |
| `VIDEO_MEETING_BASE_URL` | video consult rooms; point at self-hosted Jitsi or JaaS for clinical use |
| `AGENT_TIMEZONE` | hospital timezone (default `Asia/Kolkata`) |

Secrets live only in `.env` (git-ignored). The browser never sees an API key: realtime sessions use short-lived client secrets minted by the backend.

---

## Testing

```powershell
# backend: deterministic and offline (mock LLM, voice and translation)
Set-Location backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check app tests

# frontend
Set-Location ..\frontend
npm test
npm run build
```

**Live end-to-end check** (real conversations against the running backend and its configured LLM, the same endpoint the voice relay uses; seeds a throwaway patient through the staff APIs):

```powershell
Set-Location backend
.\.venv\Scripts\python.exe tests\e2e\live_capabilities.py            # all scenarios
.\.venv\Scripts\python.exe tests\e2e\live_capabilities.py --only hindi_booking
```

It covers booking, rescheduling and cancelling by voice, triage and emergencies, doctor and hospital questions, records with every offered PDF downloaded and verified, the care-team relay, and Hindi↔English switching mid-conversation, and fails on deflections or a prompt repeated three times.

The suites cover booking safety (no write before confirmation, idempotency, past-slot rejection), timezone correctness, agent flows replayed from real transcripts (including mixed Hindi/English), care-team relay and internal-note isolation, document access control, and the realtime voice session.

---

## Safety & privacy by design

- **Confirm-before-write** for every state change; ambiguous speech is treated as "not yet".
- **No diagnosis, no medicine advice:** clinical questions are routed to a doctor; emergencies get emergency guidance first.
- **Least privilege:** patients see only their own released records; staff see their role's queues; internal notes are staff-only.
- **Audit log** of administrative changes. No secrets in code or the frontend.

## Known limitations

- Payments are recorded at the billing counter; there is no online payment gateway yet.
- Staff are notified in their inbox only (no SMS/email channel).
- Public `meet.jit.si` is a demo default, not a compliant clinical video setup.

---

<div align="center">

Built as a production-grade reference for **voice-first agentic AI in healthcare operations**.

</div>

# RAG & Multilingual Architecture (including AI4Bharat IndicTrans2 Investigation)

This document describes the prototype retrieval pipeline. The [voice coordination specification](VOICE_COORDINATION_ARCHITECTURE.md#deep-retrieval) adds facility and audience scoping, source validity, hybrid ranking, and authorized access to structured patient and vendor data.

## 1. Retrieval-Augmented Generation (RAG) Architecture

The Patient Journey Assistant grounds hospital policy and operational answers in an indexed PostgreSQL + `pgvector` knowledge base without introducing heavy external AI orchestration frameworks.

### End-to-End Ingestion & Retrieval Pipeline

1. **Synthetic Hospital Knowledge Base (`backend/data/knowledge_base/`)**:
   - `01_hospital_faqs.md` — Hours, amenities, guest Wi-Fi, wheelchairs, parking, urgent care routing
   - `02_registration_procedures.md` — Required documents, turnaround times, pre-registration
   - `03_visiting_hours.md` — General wards, ICU windows, pediatrics/maternity badge rules
   - `04_department_locations.md` — Building & floor directory across Buildings A, B, and C
   - `05_appointment_policies.md` — Confirmation rules, 15-minute arrival grace period, 4-hour cancellation window
   - `06_insurance_and_billing_faqs.md` — Synthetic accepted plans, co-pays, pre-authorization, financial counseling
   - `07_discharge_procedures.md` — Clinician approval requirement, pharmacy pickup, clinical translation safety rule
   - `08_follow_up_policies.md` — Follow-up scheduling, 48h/24h reminders, journey completion criteria

2. **Extraction & Chunking (`app/modules/rag/extractor.py`, `chunker.py`)**:
   - Extracts UTF-8 text from `.md`, `.markdown`, `.txt`, `.json`, and text `.pdf` files with SHA-256 `content_hash` tracking for idempotent re-ingestion.
   - Splits documents by `##` section headings and overlapping character windows (~650 chars, 100-char overlap), prepending title + section heading context.

3. **Embeddings & Storage (`app/modules/rag/embeddings/`, `models.py`)**:
   - `EmbeddingProvider` abstraction supports `gemini` (`gemini-embedding-001` configured to `output_dimensionality=768`) and `deterministic` (offline 768-dimensional signed-projection vectors for development and CI tests).
   - Stored in `knowledge_documents` and `knowledge_chunks` using PostgreSQL 17 `pgvector` `vector(768)` with an HNSW cosine index (`ix_knowledge_chunks_embedding_hnsw` using `vector_cosine_ops`).

4. **Grounded Retrieval & Anti-Hallucination Guardrail (`app/modules/rag/retriever.py`, `orchestrator.py`)**:
   - Native PostgreSQL `cosine_distance` search (`ORDER BY embedding <=> query_vec`) retrieves top-`k` chunks from `is_approved_source = TRUE` documents.
   - Chunks below `RAG_MIN_SIMILARITY_SCORE` (`0.25`) are filtered out.
   - If zero chunks pass the threshold (`sufficient_evidence = False`), the assistant **bypasses creative LLM rewriting** and responds strictly that it does not have sufficient verified hospital policy information, directing the patient to hospital staff.
   - When sufficient evidence is found, answers cite exact source documents (`source_key`, `title`, `section_heading`, `similarity_score`) rendered in the patient chat UI.

---

## 2. AI4Bharat IndicTrans2 Investigation & Multilingual Design

### Supported Initial Languages & FLORES-200 Codes

| App Code | Language | Script | IndicTrans2 / FLORES Tag |
| --- | --- | --- | --- |
| `en` | English | Latin | `eng_Latn` |
| `hi` | Hindi | Devanagari | `hin_Deva` |
| `kn` | Kannada | Kannada | `kan_Knda` |
| `bn` | Bengali | Bengali | `ben_Beng` |

### Findings from IndicTrans2 Technical Investigation

- **Architecture & Directions**: AI4Bharat's IndicTrans2 provides open-source sequence-to-sequence NMT models across all 22 scheduled Indian languages + English (`indic-en`, `en-indic`, and `indic-indic`), using `IndicTransToolkit` (`IndicProcessor`) for script normalization and entity preservation.
- **Model Sizes & Runtime Characteristics**:
  - **Distilled (`ai4bharat/indictrans2-en-indic-dist-200M` / `indic-en-dist-200M`)**: ~200M parameters; feasible on CPU or modest GPUs via PyTorch, CTranslate2, or quantized ONNX weights.
  - **Base (`1B`)**: ~1B parameters; higher translation accuracy but heavy memory/compute requirements (GPU + FlashAttention-2 recommended).
- **Architectural Integration Decision**:
  - Embedding PyTorch + HuggingFace `transformers` + `IndicTransToolkit` directly inside the core FastAPI modular monolith would add multi-gigabyte image bloat and slow API startup.
  - Instead, translation is decoupled behind `TranslationProvider` (`app/modules/ai_assistant/translation/`):
    - `indictrans2_http` (`IndicTrans2HttpProvider`): sends FLORES-200 tagged requests to a dedicated self-hosted IndicTrans2 inference sidecar/service.
    - `indictrans2_local` (`IndicTrans2LocalProvider`): optional lazy-loaded in-process HuggingFace + `IndicTransToolkit` adapter if ML packages are installed in the environment.
    - `gemini` (`GeminiTranslationProvider`): cloud translation option via `google-genai`.
    - `mock` (`MockMultilingualProvider`): deterministic offline query normalization (`hi`/`kn`/`bn` -> `en`) and localized response formatting for testing and local runs.

### Medical Terminology & Clinical Safety Guardrails

1. **No Unapproved Translation of Clinical Discharge Instructions**:
   - `Discharge` records store `source_language` and `approved_translations_json`, which **only an authorised doctor/admin** can populate during `POST /api/v1/discharge/{id}/approve`.
   - `GET /api/v1/discharge/visit/{visit_id}/localized?language=...` and the assistant's `DISCHARGE_INSTRUCTIONS` tool check whether a staff-approved translation exists for the patient's language.
   - If no staff-approved translation exists, machine translation is **strictly blocked** (`ClinicalInstructionGuard`). The endpoint returns the verbatim approved instructions (`translation_approved=False`) alongside a localized clinical safety notice directing the patient to hospital staff for an official medical translation.
   - Translated discharge drafts are **never** automatically marked `approval_status = approved`.

2. **Incorrect Translation Detection (`TranslationSafetyValidator`)**:
   - Every non-clinical translation is checked for preserved numbers/timings/dosages (`10 mg`, `10:00 AM`, `4 hours`), intact policy/clinical negations (`do not`, `never`, `नहीं`, `ಬೇಡ`, `না`), and non-empty output. Any corrupted translation fails validation and falls back safely to the verified English source text.

3. **Persistent Preferred Language**:
   - Patient language choice (`en`, `hi`, `kn`, `bn`) is synchronized between `patients.preferred_language`, `ai_conversations.language`, and message turns so multi-turn conversations and resumed sessions retain the patient's preferred language.

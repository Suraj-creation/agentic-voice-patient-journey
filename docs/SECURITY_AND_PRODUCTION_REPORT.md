# Security Review, Clinical Boundaries & Known Limitations Report

The [clinical safety specification](VOICE_COORDINATION_ARCHITECTURE.md#safety-boundaries-and-production-review) and [access matrix](PATIENT_JOURNEY_AND_ACCESS.md#permission-matrix) define rollout requirements. The verification matrix below describes the existing prototype baseline and does not represent production approval.

## 1. Security Control Verification Matrix

| Area | Implemented Control | Verification Status |
| --- | --- | --- |
| Password Hashing | Argon2id via `pwdlib` (`hash_password`, `verify_password`); plaintext never stored or serialized | Verified in `test_phase2` & `test_phase8` (`$argon2id$`) |
| JWT Authentication | HS256 signed access tokens (`sub`, `role`, `type="access"`, `exp`, `jti`); tampered/expired/inactive tokens rejected (`401`) | Verified in `test_phase8` |
| Role-Based Access Control | `require_roles(...)` & service ownership checks across Patient, Receptionist, Nurse, Doctor, Admin roles | Verified in `test_phase3`, `test_phase5`, `test_phase7` |
| Patient Record Isolation | Patient IDs resolved from authenticated `user_id`; cross-patient read/write/spoofing blocked (`403`) | Verified in `test_phase3`, `test_phase5`, `test_phase7` |
| Input Validation | Strict Pydantic v2 schemas (`extra` validation, bounds, lengths, enum constraints) + state transition guards | Verified across all integration suites |
| SQL Injection Protection | SQLAlchemy 2.0 parameterized ORM queries (`select`, bound parameters) + pgvector ORM expressions | Verified with SQLi payloads in `test_phase8` |
| CORS Configuration | Origin whitelist loaded from `CORS_ORIGINS` env setting (`CORSMiddleware`) | Verified in `test_phase1` & `test_phase8` |
| Env & Secrets Management | Pydantic `Settings` reads `.env`; `.gitignore` excludes `.env*` except `.env.example`; no API keys sent to React | Verified via `git ls-files .env*` |
| Audit Logging | Immutable `journey_events` trail + structured JSON logs redacting passwords, bearer tokens, keys, phone, address | Verified in `test_phase1`, `test_phase3`, `test_phase4` |
| AI Endpoint Rate Limiting | Sliding-window `ai_rate_limiter` (`AI_RATE_LIMIT_REQUESTS`, `429` + `retry_after_seconds`) on AI & RAG endpoints | Verified in `test_phase8` |
| Safe Error Handling | Global RFC 7807 handlers (`register_exception_handlers`) return generic messages + `trace_id` on `500` errors | Verified in [exceptions.py](file:///c:/Users/manis/OneDrive/Desktop/Patient_Journey_Assistant/backend/app/core/exceptions.py) |
| Clinical / AI Boundaries | Medical diagnosis/prescriptions routed to staff; proposals require patient confirmation; discharge MT blocked without staff approval | Verified in `test_phase5`, `test_phase6`, `test_phase7` |

---

## 2. Explicit Statement on Production Readiness

**Passing automated tests does NOT make this system production-ready for real hospital operations.**
All data in this project is strictly synthetic. Before handling real patients or clinical workflows, the following security, privacy, operational, and clinical validation requirements remain outstanding.

---

## 3. Remaining Security, Privacy, Operational & Clinical Gaps (Known Limitations)

1. **Token Storage & Session Lifecycle**:
   - The React SPA currently stores JWT access tokens in browser `localStorage` and does not implement refresh token rotation or server-side token revocation (`jti` blocklist).
   - *Production requirement*: Migrate to `HttpOnly; Secure; SameSite=Strict` cookies with CSRF protection, short token lifetimes, refresh token rotation, and immediate revocation on logout/password reset.

2. **Transport Security & Edge Hardening**:
   - Local development serves plain HTTP cleanly inside localhost without TLS certificates or a WAF.
   - *Production requirement*: Terminate TLS 1.3 via a reverse proxy (e.g., Nginx/IIS/cloud ALB), configure HSTS and strict Content-Security-Policy (CSP), and restrict backend port exposure to trusted internal networks.

3. **Distributed Rate Limiting & Multi-Worker Scheduling**:
   - `SlidingWindowRateLimiter` (`app/core/rate_limit.py`) and `notification_poll_loop` run in-process. Running multiple `uvicorn` workers would multiply rate-limit budgets and trigger duplicate poll loops.
   - *Production requirement*: Back rate limits with a shared store (e.g., Redis/Nginx ingress) and use distributed locking (`SELECT ... FOR UPDATE SKIP LOCKED`) or a dedicated single-leader scheduler for notification dispatch.

4. **Regulatory Compliance & Privacy Governance (HIPAA / GDPR / DISHA / DPDP)**:
   - Patient records are synthetic demo placeholders without formal field-level KMS encryption at rest, BAAs with external LLM API vendors (Gemini), configurable data retention/erasure workflows, or immutable tamper-evident WORM audit storage.

5. **Clinical Validation & Translation Sign-Off**:
   - Deterministic fallback embeddings, simulated queue wait times (`12 min` heuristic), and machine translations (`IndicTrans2` / Gemini / mock) are for demonstration only and have **not** undergone clinical safety evaluation, prospective bias auditing across patient populations, or medical device software validation (e.g., IEC 62304 / SaMD review).
   - Multilingual UI labels and non-English RAG/MT flows require hospital bilingual clinician review prior to clinical deployment.

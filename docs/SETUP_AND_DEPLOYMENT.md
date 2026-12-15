# Setup & Deployment Guide (Windows 11 PowerShell)

## 1. Prerequisites
- Python 3.12+
- Node.js 20+ and npm
- PostgreSQL 17/18 (or local SQLite `patient_journey_dev.db` for quick-start)

## 2. Environment Variables
Copy `.env.example` to `.env` and replace placeholder secrets before launching:
```powershell
Copy-Item .env.example .env
```
Ensure `.env` defines a strong `JWT_SECRET_KEY` (32+ characters). Never commit `.env` to Git.

Voice mode requires a fresh patient opt-in through the assistant. The default mock STT cannot transcribe microphone recordings. For a speech pilot, approve a provider and its data flow, then configure `VOICE_PROVIDER` and the matching speech deployments or credentials. Increment `VOICE_CONSENT_REVISION` when the agreed notice or processing terms change for the same provider.

## 3. Database Setup

### Option A: Local SQLite Quick-Start (Active Default)
`.env.example` configures `DATABASE_URL=sqlite+pysqlite:///./patient_journey_dev.db` so the application runs immediately without external services.

### Option B: Local PostgreSQL 17/18
Create the `app_user` role and `patient_journey` database in your local PostgreSQL server, set `POSTGRES_PASSWORD` and `DATABASE_URL` in `.env`, then run Alembic migrations:
```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m alembic upgrade head
```
*(If `pgvector` is installed in PostgreSQL, `KnowledgeChunk` automatically uses native HNSW cosine similarity; otherwise it falls back cleanly to standard SQLAlchemy retrieval.)*

## 4. Running Backend & Frontend
```powershell
# Terminal 1: Backend (localhost:8000)
Set-Location backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2: Frontend (localhost:5173)
Set-Location frontend
npm install
npm run dev
```

- Frontend UI: `http://localhost:5173/`
- Backend Swagger UI: `http://localhost:8000/docs`
- Backend Health & Readiness: `http://127.0.0.1:8000/api/v1/health`

## 5. Running Automated Test Suites
```powershell
# Backend lint + tests
Set-Location backend
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\python.exe -m pytest -v

# Frontend component tests + production build
Set-Location frontend
npm test
npm run build
```

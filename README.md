# Patient Journey Management System

Modular monolithic application for a multilingual AI-powered Patient Journey Management System.

## Project Structure

```text
.
├── backend/            # Python 3.12 + FastAPI + SQLAlchemy 2.0 + Pydantic Settings
├── docs/               # Architecture, RAG, workflow, security, and setup documentation
├── frontend/           # React + TypeScript + Vite + Tailwind CSS + shadcn/ui
├── infrastructure/     # Local PostgreSQL setup scripts
├── .env.example        # Environment variable template (no real credentials)
├── .gitignore
└── README.md
```

---

## Prerequisites (Windows 11)

- **Python 3.12+**
- **Node.js 20+** and **npm**
- **PostgreSQL 17/18** (local service) or **SQLite** for local quick-start
- **PowerShell**

---

## 1. Environment Configuration (PowerShell)

```powershell
Copy-Item .env.example .env
notepad .env
```

> Never commit `.env` to Git. Source code contains zero hardcoded database passwords or API keys.

---

## 2. Database Setup

### Option A: Local PostgreSQL (Recommended for PostgreSQL source of truth)
Create role `app_user` and database `patient_journey` in your local PostgreSQL instance, set `POSTGRES_PASSWORD` and `DATABASE_URL` in `.env`, then run migrations:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m alembic upgrade head
```

### Option B: Local SQLite Quick-Start (Zero external DB setup)
Leave `DATABASE_URL=sqlite+pysqlite:///./patient_journey_dev.db` in `.env` and run `alembic upgrade head`.

---

## 3. Backend Setup (FastAPI on `localhost:8000`)

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Health check: `http://127.0.0.1:8000/api/v1/health`
- Swagger UI: `http://127.0.0.1:8000/docs`

Run backend lint and tests:

```powershell
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\python.exe -m pytest -v
```

---

## 4. Frontend Setup (React + Vite on `localhost:5173`)

```powershell
Set-Location frontend
npm install
npm run dev
```

- Application UI: `http://localhost:5173/`
- Tests & build: `npm test` and `npm run build`

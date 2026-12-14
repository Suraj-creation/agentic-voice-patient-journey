# Backend Setup (Windows PowerShell)

Python 3.12 + FastAPI + SQLAlchemy 2.0 + Pydantic Settings modular monolith backend.

## Structure

- `app/main.py`: FastAPI app factory, CORS middleware (`http://localhost:5173`), request logging, `/docs` Swagger UI.
- `app/core/config.py`: Pydantic `Settings` loading `.env` (or `../.env`).
- `app/core/exceptions.py`: RFC 7807 problem-details exception handlers.
- `app/core/logging.py`: Structured JSON logger with secret/PII redaction.
- `app/db/base.py`: SQLAlchemy 2.0 `DeclarativeBase` and timestamp/UUID mixins.
- `app/db/models_registry.py`: Central model registry for Alembic discovery.
- `app/db/session.py`: Engine, `SessionLocal`, `get_db`, and `check_db_readiness`.
- `app/modules/*/models.py` & `schemas.py`: SQLAlchemy 2.0 models and Pydantic v2 schemas for the 13 domain entities.
- `alembic/`: Alembic migration environment and schema versions.
- `app/modules/health/router.py`: `GET /api/v1/health` (plus `/live` and `/ready`).

## Setup & Run

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## Verification

```powershell
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\python.exe -m pytest
```

# Architecture Overview

The [production refactor specification](VOICE_COORDINATION_ARCHITECTURE.md) defines the target for one persistent patient conversation across hospital, clinician, laboratory, pharmacy, and billing workflows. Start with the [repository assessment](CURRENT_SYSTEM_ASSESSMENT.md), [journey and permission specification](PATIENT_JOURNEY_AND_ACCESS.md), and [implementation roadmap](superpowers/plans/2026-12-15-voice-coordination.md).

## Historical Phase 1 baseline

The scope below describes the original foundation. The current checkout ships later phases and supports a native Windows SQLite quick-start. The Docker Compose reference below records the original plan.

This repository implements the initial foundation for an AI-powered **Patient Journey Management System** using a **modular monolithic architecture**.

## Principles

1. **Modular Monolith:** Single deployable FastAPI backend organized by domain modules under `backend/app/modules/`.
2. **PostgreSQL 17 as Source of Truth:** Relational persistence configured via SQLAlchemy 2.0 and Docker Compose.
3. **No Direct LLM DB Writes (Future Milestones):** When AI/RAG modules are added later, the LLM will only propose structured actions executed through validated backend APIs.
4. **FHIR-Ready & Synthetic Data Only:** Domain models will align with FHIR R4 concepts and exclusively use synthetic hospital/patient data.

## Current Phase 1 Scope

- **Frontend (`frontend/`):** React + TypeScript + Vite + Tailwind CSS + shadcn/ui landing page with live backend health check (`http://localhost:5173`).
- **Backend (`backend/`):** Python 3.12 + FastAPI + SQLAlchemy 2.0 + Pydantic Settings + CORS + `GET /api/v1/health` + Swagger UI (`/docs`) on `http://localhost:8000`.
- **Database (`docker-compose.yml`, `infrastructure/`):** PostgreSQL 17 container (`patient_journey` DB, `app_user` role, port `5432`, persistent `postgres_data` volume, `pg_isready` health check, credentials loaded exclusively from `.env`).

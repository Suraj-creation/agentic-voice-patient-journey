# Frontend Setup (Windows PowerShell)

React + TypeScript + Vite + Tailwind CSS + shadcn/ui foundation.

## Structure

- `src/api/health.ts`: Typed client for `GET /api/v1/health`.
- `src/components/ui/`: shadcn/ui primitives (`badge`, `button`, `card`, `input`).
- `src/features/landing/LandingPage.tsx`: Initial landing page displaying the 6-stage journey roadmap and live backend/PostgreSQL health check.
- `src/types/health.ts`: TypeScript contracts.

## Setup & Run

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

## Typecheck & Production Build

```powershell
cd frontend
npm run build
```

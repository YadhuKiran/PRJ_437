# AGENTS.md — SafeReport

## Scope and safety rules
- Monorepo: `backend/` (FastAPI), `frontend/` (React/Vite), `docs/`, `review/`, `verification/`, `Dockerfile`, `run_replit.sh`.
- AI is decision support only: no autonomous decisions, no authority contact/disclosure, no irreversible action.
- Never put survivor narratives or contact PII in logs, audit details, history state, URLs, or test fixtures. Tests/demos are synthetic only.
- Do not assume planned features exist. Verify against source and tests before claiming completion.
- Update `docs/IMPLEMENTATION_PLAN.md` when implementation status changes; keep `README.md` for run/config reference and `PROGRESS.md` for historical notes.

## Current architecture (source-verified)
- Backend: `backend/app/main.py:32` is the FastAPI app. Routers: auth, reports, AI analysis, AI status, resources/audit, evidence, safety plans (`main.py:118-124`).
- Services: `auth.py` (JWT HS256 + PBKDF2-HMAC-SHA256, RBAC), `case_access.py` (case assignment checks), `ratelimit.py` (per-process), `audit.py`, `risk_engine.py` (deterministic scoring v2.0.0), `evidence_store.py` (AES-256-GCM, SHA-256, optional S3/ClamAV), `safety_plan.py`.
- Database: SQLAlchemy 2 models in `backend/app/models.py`; PostgreSQL or SQLite fallback (`database.py:15-33`); Alembic revisions `0001_baseline`, `0002_evidence_vault`, `0003_safety_plans`, `0004_drop_redundant_indexes`, `0005_case_assignments`.
- AI: `backend/app/ai/` selects `jev | llm | mock`; provider output is validated, then scored deterministically by risk engine. `llm` is the only prose-summary path; `jev`/`mock` are structured/deterministic.
- Frontend: React 18 + TypeScript + Vite 5, state-based navigation in `frontend/src/App.tsx:28-94` (no router), custom CSS tokens, `lucide-react`, custom fetch wrapper `frontend/src/api.ts`. Pages/components are under `frontend/src/pages/` and `frontend/src/components/`.
- Deployment: Docker multi-stage image and Replit single-service script serve committed `frontend/dist`; unknown `/api/*` returns 404 (`main.py:164-169`).

## Status summary
- Completed: report submission/tracking, staff login/me/change-password, RBAC, case-level assignment authorization and admin UI, risk analysis + human override, audit, resources, evidence vault with redaction/integrity, safety plans, static legal-rights prototype, deployment-configured support directory prototype, vetted referral sources, NGO portal access, legal-aid appointment booking, always-on EICAR plus optional fail-closed ClamAV, migrations with passing `alembic check`, documented backup/recovery procedure, security headers/rate limits, backend/frontend test suites, CI including migration drift check, Docker/Replit scaffolding.
- Partial: deployment-specific restore drill, provider resilience (D5), evaluationfeedback loop (D6), multilingual/chunked extraction (D7), governed legal-rights corpus/jurisdiction review, document/OCR and voice-to-report, frontend coverage for remaining pages/components.
- Pending: governed legal-rights corpus, document/OCR assistant, voice-to-report, offline PWA, education CMS, advanced admin, MFA, session revocation, shared Redis rate limiting, pgvector/Celery/Tesseract/STT.
- Deliberately omitted: tracking PIN, wizard evidence upload, fabricated notification feed, dark mode, automatic escalation/disclosure.

## Known issues to respect
- D1/D3 resolved: `0004_drop_redundant_indexes` removes the redundant indexes idempotently, baseline no longer creates them, and CI runs `alembic check`.
- D2 resolved: `README.md` documents database, evidence-blob and KEK backups, retention/encryption policy and a scratch restore drill; each deployment still needs its own drill.
- Code-level gaps: `verify_password()` uses `==` not constant-time comparison; production seed guard is narrower than docs; fallback AI still reports selected provider/`ai_available=True`; `ErrorBoundary` fallback lacks Quick Exit; `apiUpload()`/`apiBlob()` have no timeout; `OPENROUTER_API_KEY` fallback is undocumented; client role gating reads `localStorage` and is not authoritative.
- Documentation drift: README/PROGRESS contain older historical test-count snapshots; `docs/IMPLEMENTATION_PLAN.md` is the authoritative status summary.
- Deployment evidence gaps: Docker image, Replit platform, live Jev/LLM, Linux/managed PostgreSQL are documented but not fully verified.

## Setup and testing commands
Run backend and frontend commands from their own directories (do not chain `cd backend && ... && cd frontend` in one shell).

Backend setup (PowerShell):
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
copy .env.example .env
python -m alembic upgrade head
python -m app.seed
python -m uvicorn app.main:app --reload
```

Backend tests and checks:
```powershell
cd backend
python -m unittest discover -s tests -v
python -m scripts.calibrate
python -m scripts.calibrate --overrides
$env:DATABASE_URL="sqlite:///./ci_migration_check.db"
python -m alembic upgrade head
python -m alembic check
python -m alembic downgrade base
```

Frontend setup and tests:
```powershell
cd frontend
npm install
npm run dev
npm test
npm run typecheck
npm run build
```

CI uses `npm ci`, `npx tsc --noEmit`, `npm test`, and `npm run build`; backend uses Python 3.11 and frontend Node 20 (`.github/workflows/ci.yml:18-58`).

## Working rules
- After completing every task, append a dated outcome to `PROGRESS.md` before reporting completion.
- Keep migrations as the schema source of truth; verify `alembic check` passes before generating a new revision.
- After any frontend source change, run `npm run build` from `frontend/` and include regenerated `frontend/dist` in the change.
- Preserve Quick Exit, no third-party passive requests, human override recording, and restricted `viewer` payload behavior.
- Do not add secrets or production credentials to files; use environment variables.
- Do not commit unless explicitly requested.

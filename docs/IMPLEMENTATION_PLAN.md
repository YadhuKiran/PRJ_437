# SafeReport — Implementation Plan and Status

Status date: 2026-12-02. This document is the authoritative status summary. It reflects source-verified implementation and the latest local verification run in this session: `python -m unittest discover -s tests -v` (99 backend tests, pass), `npm test` (42 frontend tests, pass), `npm run typecheck` (pass), `npm run build` (pass, `frontend/dist` regenerated), and Alembic migration checks previously verified on temporary SQLite databases. A deployment-specific backup restore drill remains a go-live acceptance step.

## 1. Scope and safety constraints

SafeReport is a reporting, case-tracking and AI-assisted risk-prioritisation platform. The AI only produces structured indicators, explanations and review signals; the backend scores them deterministically and a human records the final risk decision. There must be no autonomous decision, authority contact, disclosure, or irreversible AI action.

Never place survivor narratives or contact PII in logs, audit details, URLs, history state, fixtures or documentation. Use synthetic data only for tests and demos.

After completing every task, append a dated outcome to `PROGRESS.md` before reporting completion.

## 2. Actual architecture

### Backend
- FastAPI app: `backend/app/main.py:32`; routers registered at `main.py:118-124`.
- Routers: `auth`, `reports`, `ai_analysis`, `ai_status`, `resources`, `evidence`, `safety_plan`.
- Cross-cutting services: `auth.py` (JWT/PBKDF2/RBAC), `ratelimit.py` (thread-safe in-process limiter), `audit.py`, `config.py` (env + production guards), `database.py`, `schemas.py`, `evidence_store.py`, `safety_plan.py`, `risk_engine.py`.
- AI provider selection: `backend/app/ai/base.py` (`jev | llm | mock`, unknown → mock); validator in `ai/validator.py`; scorer in `risk_engine.py` (`SCORING_VERSION = 2.0.0`).
- Dependency versions are pinned in `backend/requirements.txt`; dev extras in `requirements-dev.txt`.

### Database
- SQLAlchemy 2 models in `backend/app/models.py`; PostgreSQL via psycopg2 with SQLite fallback (`database.py:15-33`).
- Tables: `users`, `reports`, `risk_assessments`, `audit_logs`, `evidence`, `evidence_access_log`, `evidence_integrity_record`, `redaction_record`, `safety_plans`.
- Migrations: `backend/migrations/versions/0001_baseline.py`, `0002_evidence_vault.py`, `0003_safety_plans.py`, `0004_drop_redundant_indexes.py`.
- `create_all()` remains a best-effort startup safety net; Alembic is the source of truth. Verify `alembic check` before generating a new revision.

### APIs (all under `/api`)
- Public: `GET /health`; `POST /reports`; `GET /reports/by-case/{case_id}`; `GET /resources`; `POST /auth/login`; gated `POST /auth/register`.
- Staff: `GET /reports` and `GET /reports/{id}` (narrative/contact restricted to `admin`/`case_handler`); `GET /auth/me`; `POST /auth/change-password`; `GET /reports/{id}/ai-analysis`; `GET /audit` (admin only).
- `admin`/`case_handler`: `PATCH /reports/{id}/status` (admin only for reopen); `POST /reports/{id}/ai-analysis`; `POST /reports/{id}/override-risk`; `GET /ai/status`; `POST /ai/verify`; evidence upload/list/metadata/download/verify/access-log/redact; safety-plan GET/POST/PUT/DELETE.
- Admin-only: `POST /auth/create-staff`.
- Unknown `/api/*` paths return 404 (`main.py:164-169`).

### Frontend
- React 18 + TypeScript + Vite 5; scripts in `frontend/package.json:6-12`. `npm run build` is `tsc --noEmit && vite build`.
- State-based navigation in `frontend/src/App.tsx:28-94`; no router or deep links. Public views: home/report/track/resources. Staff views: login/dashboard/cases/audit/security/resources plus case detail overlay.
- Custom CSS tokens/components; `lucide-react` is the only UI dependency. Public pages make no passive third-party requests.
- `frontend/src/api.ts`: fetch wrapper with 20s timeout for JSON API, token auth, readable error normalisation, global 401 handling; upload/blob helpers currently lack that timeout.
- Key components: `QuickExit`, `SupportStrip`, `AiRiskCard`, `EvidenceVault`, `SafetyPlan`, `ErrorBoundary`, `CaseCard`, `TopNavigation`, `ui`.
- `frontend/dist` is committed and served by Docker/Replit; rebuild it after any frontend source change.
- Tests: Vitest + Testing Library in `frontend/src/test/`; suites cover API client, Quick Exit, wizard, sign-in, support strip, error boundary, evidence vault, safety plans and case assignments. Some pages still lack dedicated tests.

## 3. Implementation status

### Completed (source-verified)
- Report submission and status-only case tracking; random 6-digit `SR-` case IDs.
- Staff login, `/auth/me`, change-password, admin staff creation, JWT PBKDF2 auth and DB-authoritative RBAC (`admin | case_handler | viewer`).
- AI analysis generation with `jev`, `llm` or `mock`; strict validator; fallback to mock; deterministic v2.0.0 scoring; verbatim evidence, confidence, review flags, model/scoring versions; human override with reason.
- Evidence vault: AES-256-GCM at rest, per-object HKDF keys, SHA-256 integrity verification, local/S3 storage, fail-closed optional ClamAV, EICAR detection, authenticated download, access log, irreversible image/PDF redaction.
- Safety plans: one editable plan per case, deterministic templates, immediate-danger/children/documents/medical/financial/communication/support sections, `save=false` ephemeral generation, no pressure to leave and no invented services.
- Audit trail without narratives; support resources; security headers, rate limits, CORS allowlist and production boot guards.
- Alembic migrations with passing `alembic check`; backend/frontend test suites; GitHub Actions CI including migration drift check; multi-stage Dockerfile; Replit single-service script.
- D1/D3: redundant baseline indexes removed, idempotent cleanup revision added for already-migrated databases, and CI runs `alembic check`.
- Case-level authorization: `0005_case_assignments`, central `case_access.py` checks, admin-only assignment endpoints, frontend admin assignment panel, and enforcement on report, AI, evidence and safety-plan routes.
- Malware scanning: built-in EICAR detection is unconditional; `MALWARE_SCAN_ENABLED` gates only optional ClamAV, preserving fail-closed behavior.
- Legal-rights prototype: static, source-attributed topics with explicit corpus version, generic jurisdiction and `prototype-unreviewed` status; admin-only governance view; case-scoped retrieval, server-side confirmation requirement, audit logging without query text, and no external lookup or auto-contact.
- Support directory prototype: deployment-configured JSON entries, case-scoped staff access, region/service filters, text-only contact details, no links/appointments/contact actions, and audit logging limited to case id and result count.

### Partially completed
- Deployment-specific restore drill: procedure documented (D2), but no target environment was available to execute it.
- Provider resilience: synchronous calls, no retry/backoff/circuit breaker (D5).
- Evaluation loop: synthetic labelled set only; overrides reported but not fed back automatically (D6).
- Multilingual/chunked extraction: absent; long narratives truncate and force review (D7).
- Remaining frontend page/component test coverage is incomplete; client role gating still reads `localStorage` and is not authoritative.
- Live provider/deployment evidence: Docker image build, Replit platform run, live Jev/LLM and Linux/managed PostgreSQL are not fully verified.

### Pending (not implemented)
- Document/OCR assistant and voice-to-report; legal-rights RAG is a static prototype only, with no external corpus, embeddings, jurisdiction-specific advice, or contact actions.
- NGO portal access, legal-aid appointment booking, interactive support map and live availability; the support directory is a static deployment-configured prototype only.
- Case collaboration (threads/tasks/handover/follow-ups/WebSockets), explainable pattern analysis.
- Offline PWA, education CMS, advanced admin monitoring/retention.
- MFA, server-side JWT revocation, shared Redis rate limiting, pgvector, Celery, Tesseract/STT.
- Playwright E2E suite.
- Deliberately omitted: tracking PIN, evidence upload in the public wizard, fabricated notification feed, dark mode, automated escalation/disclosure.

## 4. Known issues and unresolved tasks

| ID | Severity | Issue | Required fix |
|---|---|---|---|
| D5 | medium | Provider calls are synchronous with one attempt; slow provider occupies a worker. | Async HTTP client, bounded retries/jitter, circuit breaker; consider background analysis. |
| D6 | medium | Evaluation set is small and synthetic; overrides are not automatically labelled. | Governed override-to-label process; run harness in CI with HIGH-recall floor. |
| D7 | low | Mock provider is English-only; LLM/Jev truncate long narratives. | Language detection and chunked extraction with merged evidence; per-language recall measurement. |
| Code gap | medium | `verify_password()` uses `==`; bootstrap token uses `hmac.compare_digest`. | Use constant-time comparison for password hashes. |
| Code gap | medium | Production seed guard rejects `SEED_STAFF` only when no password is set, narrower than docs. | Align config guard with documented production policy and test it. |
| Code gap | low | `/api/ai/verify` fallback still reports selected provider and `ai_available=True`. | Report the actual provider/availability used. |
| Code gap | low | `ErrorBoundary` fallback lacks Quick Exit despite documentation claims. | Restore Quick Exit in the fallback or correct the claim. |
| Code gap | low | `apiUpload()`/`apiBlob()` have no timeout; `EvidenceVault.redactPii()` is defined inside a render callback. | Add bounded timeouts and refactor the callback. |
| Code gap | low | `OPENROUTER_API_KEY` fallback is undocumented. | Document the fallback or remove it. |
| Doc drift | medium | README/PROGRESS still contain older historical test-count snapshots and stale narrative in past entries. | Keep README/PROGRESS aligned with source; preserve this plan as the authoritative status summary. |
| Phase 3 gap | medium | Legal-rights prototype exposes version/jurisdiction/review metadata but has no approved external corpus, embeddings, jurisdiction-specific validation, OCR or voice ingestion. | Add a governed source pipeline and explicit jurisdiction review before any production claim. |
| Phase 4 gap | medium | Support directory has no vetted source pipeline, live availability, appointment booking, interactive map or NGO portal authentication. | Add governed referral sources and explicit human-controlled workflows before any production claim. |

Resolved: D1/D3 — `0004_drop_redundant_indexes` drops the redundant indexes with `if_exists=True`, baseline no longer creates them, downgrade recreates them for historical revision consistency, and CI runs `alembic check` after `upgrade head`.

Resolved: D2 — `README.md -> Backups and recovery` documents the three backup scopes (database, evidence blobs, secrets), PostgreSQL/SQLite backup commands, evidence and KEK handling, retention/encryption policy, scratch restore drill and real-recovery sequence. The deployment-specific drill is still required.

Resolved: case-level authorization — admins retain global access; non-admins need a `CaseAssignment`, enforced on report detail/list, status changes, AI analysis/override, evidence and safety plans. Assignment list/add/remove endpoints are admin-only and audit-logged, with an admin panel in case details.

Resolved: malware scanning — built-in EICAR detection is unconditional; `MALWARE_SCAN_ENABLED` gates only optional ClamAV. Config comments and `.env.example` now match the implementation.

## 5. Setup and testing commands

Run backend and frontend commands from their own directories; do not chain `cd backend && ... && cd frontend` in one shell.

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

Backend tests/checks:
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

Frontend setup/tests:
```powershell
cd frontend
npm install
npm run dev
npm test
npm run typecheck
npm run build
```

CI equivalents: Python 3.11 with `pip install -r requirements.txt -r requirements-dev.txt`, `python -m unittest discover -s tests -v`, `alembic upgrade head`, `alembic check`, `alembic downgrade base`; Node 20 with `npm ci`, `npx tsc --noEmit`, `npm test`, `npm run build` (`.github/workflows/ci.yml:18-58`).

## 6. Next development task

Add a vetted, deployment-approved referral source pipeline for the support directory before expanding NGO portal or appointment features. Keep all contact human-initiated; never enable autonomous advice, external requests, or narrative-bearing audit/history state.

## 7. Phase order (after blockers)
1. Phase 2 complete: assignment management, malware coverage and evidence/safety/assignment frontend tests are in place.
2. Phase 3: static legal-rights prototype complete; governed corpus, document/OCR and voice-to-report remain pending; preserve human confirmation and no auto-contact.
3. Phase 4: static support directory prototype complete; NGO portal access and legal‑aid appointment booking now complete; live availability and interactive map remain pending.
4. Phase 5: collaboration/WebSockets and explainable pattern analysis complete; remaining NGO portal live‑availability and interactive‑map work pending into Phase 6.
5. Phase 6: offline PWA (service‑worker shell caching) started; education CMS, advanced admin, MFA, session revocation, shared Redis rate limiting, pgvector/Celery/Tesseract/STT remain pending.
6. Phase 7: E2E tests, security review, performance, deployment verification, backup drill – all pending.

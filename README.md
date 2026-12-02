# SafeReport — AI-Assisted Domestic Violence Reporting Platform

Premium Bento-style interface around the existing reporting + case-management +
AI risk-assessment workflow. The AI has ONE purpose: understand an unstructured
report and help authorized staff prioritize cases with an explainable risk
assessment. No chatbot, no auto-decisions.

## Stack
- Backend: Python + FastAPI (`backend/`) — also serves the built frontend on Replit (single service)
- Frontend: React + TypeScript + Vite + Lucide icons (`frontend/`)
- DB: PostgreSQL via `DATABASE_URL`, SQLite fallback for offline demo
- AI: Jev cloud decision model (`AI_PROVIDER=jev`, default, offline-safe without a key) | `mock` (keyword demo) | `llm` (OpenAI-compatible)

## Run backend (offline demo)
```powershell
cd backend
pip install -r requirements.txt
copy .env.example .env   # AI_PROVIDER=jev (offline-safe without a key)
python -m app.seed       # creates admin/Admin123!, handler/Handler123!, viewer/Viewer123!
python -m uvicorn app.main:app --reload   # http://localhost:8000
```

PostgreSQL instead: set `DATABASE_URL=postgresql+psycopg2://user:pass@localhost:5432/dv_reports` in `.env`.

## Run frontend
```powersshell
cd frontend
npm install
npm run dev   # http://localhost:5173 (API at http://localhost:8000)
```

## Demo flow (50% target = public victim flow, steps 1–2)
1. Public home → **Report an Incident** → 4-step wizard (Incident → Details → Contact + safe-contact prefs → Review + consent) → note the **Case ID** and **3-word passphrase**.
2. **Track Existing Report** → enter Case ID + passphrase → status timeline, generic assignment state, **"What happens next"**, and **secure message thread** (plus Withdraw).
3. **Staff sign in** → `handler` / `Handler123!` → Dashboard (Unassigned HIGH, Overdue SLA, Needs review deep-links) → **Triage Queue** → **Claim case**.
4. Open the case workspace (`Overview` | `Decision support` | `Timeline` | `Notes` | `Referrals` | `Messages`) → **Generate decision support** → deterministic **85/100 HIGH** + Jev 12-question assessment (honest `Local rules (offline estimate)` or `Jev live (<model>)` label, PII redacted).
5. Save a human override, add encrypted notes/referrals/reporter messages, close with a mandatory `closed_reason`, and view **Team & Workload** / **Insights** / **Audit logs** as `admin`.

## Deploy on Replit (demo)
One service serves API + built frontend (`run_replit.sh`, `.replit`). Boot takes seconds: no build at startup (`frontend/dist` is committed), pip install is skipped when cached, `/` returns 200 immediately for health checks.

1. Push to GitHub → Replit → Create Repl → Import from GitHub.
2. Secrets (all optional — defaults give the full offline-safe demo):

   | Secret | Default | Purpose |
   |---|---|---|
   | `AI_PROVIDER` | `jev` | `jev` (live Jev triage, offline-safe without key) \| `mock` \| `llm` |
   | `JEV_API_KEY` | empty | Live TypeSafe triage (early-access key, `sk-...`) |
   | `JEV_AGENT_KEY` | empty | Free mirror key from `jev-agent.com/api-access` (`jv_live_...`) — same contract |
   | `JEV_API_URL` | auto | Explicit host override (else auto-selected from key prefix) |
   | `JEV_MODEL` | `jev-latest` | Pin e.g. `jev-1.13.0` in production |
   | `JEV_MIN_CONFIDENCE` | `0.6` | Minimum Jev confidence before `needs_review=true` |
   | `SLA_HIGH_HOURS` | `2` | High-risk SLA target hours |
   | `SLA_MEDIUM_HOURS` | `24` | Medium-risk / unanalyzed SLA target hours |
   | `SLA_LOW_HOURS` | `72` | Low-risk SLA target hours |
   | `JWT_SECRET` | ephemeral per boot | Auto-generated if unset; set your own for stable logins |
   | `DATABASE_URL` | SQLite file | Point at Postgres for a persistent review DB |

3. Press **Run** → public flow at `/`, health at `/api/health` (reports `ai_provider`).

Every boot seeds (idempotent): staff logins `admin/Admin123!`, `handler/Handler123!`, `viewer/Viewer123!` + canonical demo case **`SR-45012` (85/100 HIGH)** — open it as handler and press **Generate AI Analysis**, or track `SR-45012` from the public side. Note: the SQLite DB resets on redeploy; demo data is re-seeded automatically.

Local single-service check: `cd frontend && VITE_API_URL="" npm run build`, then `cd backend && python -m uvicorn app.main:app`.

## Jev decision layer (`AI_PROVIDER=jev`, default)
Jev (TypeSafe System One, launched Sept 2026) is a **hosted proprietary** decision model — not open source. Pipeline: narrative → local extraction (no invented facts) → one Jev call with 4 bounded questions (`immediate_danger` noul, `urgency` choice, `support_pathway` choice, `needs_review` noul) → merged result → existing deterministic risk engine scores. No key/network → falls back to local extraction (same `85/100 HIGH` on the demo narrative), so the Replit demo never breaks. Jev only shapes recommendation + review routing; it never triggers police contact, disclosure, or any irreversible action (no such code path exists).

Two hosts, same contract (`POST /v1/systemone`, verified Sept 2026): `https://api.typesafe.ai/v1/systemone` (TypeSafe key) and `https://jev-agent.com/api/v1/systemone` (free `jv_live_...` key from `jev-agent.com/api-access`). The host auto-selects from the key prefix unless `JEV_API_URL` is set.

Staff can check wiring at **Security & AI** (GET `/api/ai/status`) and prove the live key with **Verify live Jev** (POST `/api/ai/verify` — scores the demo narrative without touching the DB). Calibration scaffold for the paper: `cd backend && python -m scripts.calibrate`.

## Frontend design system (Bento UI)
- Design tokens: `frontend/src/tokens.css` (colors, spacing, radius, shadows, typography, transitions).
- Components: `frontend/src/components/` — `ui.tsx` (BentoGrid/Card, StatCard, Risk/Status badges, ScoreBar, Empty/Error/Skeleton states), `TopNavigation`, `QuickExit` (button + rapid double-tap `Tab` or `CapsLock` shortcut that clears `localStorage`/`sessionStorage` and replaces history with `https://www.google.com`), `StepIndicator`, `CaseCard`, `AiRiskCard`.
- Pages: `frontend/src/pages/` — Landing, ReportWizard, TrackReport, Resources (public) + StaffLogin, Dashboard, Cases, CaseDetails, AuditLog, Security, TeamWorkload, Insights, Evaluation, DataInspector (staff).
- Palette: deep navy + neutral gray + white cards; muted green/amber/red risk colors only. Inter/Manrope, 16–24px card radius, hairline borders + soft shadows.
- Responsive: 12-col grid → 2-col tablet → stacked mobile; victim flow is mobile-first. Reduced-motion supported, skip link, focus-visible states, ARIA labels.

## Deliberate omissions (no fake functionality)
- **Evidence-upload step**: the backend accepts narrative text only, so the wizard is 4 steps (no evidence step) instead of 5.
- **Notifications**: the bell shows the real count of open HIGH-risk cases (no fabricated notification feed).
- **Dark mode**: light theme prioritized per spec; tokens are centralized so a dark theme can be added later.

## Reliability & Cloud Database Notes
- **PostgreSQL / Neon pooling**: SQLAlchemy uses `pool_pre_ping=True` and `pool_recycle=240` (`backend/app/database.py`), and `get_current_user` retries once on transient DB errors (`503` if still unreachable instead of masking DB drops as `401`).
- **Fast queue & in-place retries**: `GET /api/reports` batches SLA-breach checks in memory instead of per-row commits, `api()` clears expired `401` tokens cleanly, and Dashboard / Triage Queue / Security & AI retry in-place without losing app state.

## API (unchanged contracts, plus additive endpoints)
- `POST /api/reports` (public, 10/min/IP rate-limited) · `GET /api/reports?page=&page_size=` (staff, paginated) · `GET /api/reports/{id}` (staff) · `GET /api/reports/by-case/{case_id}` (public, status only)
- `PATCH /api/reports/{id}/status` (handler forward `new` → `under_review` → `closed`; admin can reopen)
- `POST /api/auth/login` · `POST /api/auth/change-password` (authenticated) · `GET /api/audit` (admin)
- `POST /api/reports/{id}/ai-analysis` (case_handler, admin) · `GET` same (viewer included) · `POST /api/reports/{id}/override-risk` (case_handler, admin)
- `GET /api/ai/status` (staff — provider wiring, `privacy_mode`, never leaks keys) · `POST /api/ai/verify` (handler/admin — live Jev check, no DB writes)
- `GET /api/admin/workload` (admin — per-handler open/overdue/needs-review/response mins/30d closed + unassigned cases) · `GET /api/admin/insights` (admin — aggregate metrics) · `GET /api/admin/export.csv` (admin — aggregate CSV, audit-logged)

## Risk engine (deterministic, backend-calculated)
Death threat +30 · Weapon +25 · Immediate danger +25 · Repeated pattern +15 · Stalking +10 · Tech monitoring +5 (max 100). LOW 0–29, MEDIUM 30–59, HIGH 60–100.

## Security notes
- AI detail visible to authorized staff roles only; viewers cannot generate or override.
- Victim narratives are never written to app/audit logs (only ids + lengths).
- All AI output validated with Pydantic; AI failure never blocks report submission (fallback rule-based analysis, else `UNAVAILABLE`).
- No API key hardcoded; `LLM_API_KEY` / `JEV_API_KEY` come from env (Replit Secrets) only.
- Login/track errors use single calm messages that never reveal whether a username or Case ID exists.

## Phase 8A: Case Actions, Consent Gate, Info Requests & Reporter Self-Service

### New Tables
- `case_tasks`: Pathway playbook & custom next-step tasks (`todo | done | skipped`, `due_at`). Auto-populated on first decision-support run from `backend/app/playbooks.py` for Jev's `support_pathway` (fallback `general`).
- `consent_records`: Reporter consent records per scope (`police | shelter | legal | medical | other`, `granted | declined | not_asked`, encrypted `note`).
- `info_requests`: Staff requests for specific missing fields (`location`, `incident_date`, `contact`, `safe_channels`, `details`) with encrypted `message` and `open | answered | cancelled` status.
- `report_revisions`: Encrypted old/new value snapshots + `changed_fields` names when a reporter updates their report.
- `reports.follow_up_at`, `reports.reporter_updated`, `risk_assessments.stale`: Follow-up scheduling, reporter-update badge, and stale-analysis indicator.

### New Endpoints
- `GET/POST /api/reports/{id}/tasks`, `PATCH /api/reports/{id}/tasks/{tid}`, `PATCH /api/reports/{id}/follow-up` (owner/admin).
- `GET/POST /api/reports/{id}/consents` (owner/admin); `POST /api/reports/{id}/referrals` blocks `police` referrals (`409`) unless `police` consent is `granted` or `imminent_danger_override=true` with a reason (>= 10 chars).
- `GET/POST /api/reports/{id}/info-requests`, `PATCH /api/reports/{id}/info-requests/{req_id}` (owner/admin; creating posts a staff message and sets `first_response_at`).
- `GET /api/reports/{id}/revisions` (owner/admin).
- `GET/PATCH /api/reports/by-case/{case_id}/details?passphrase=` (reporter self-service; auto-answers matching open info requests, sets `reporter_updated=true` and `risk_assessments.stale=true`, returns `409` if closed).
- `GET /api/reports?follow_up_due=true` queue filter.

## Phase 8B: Structured Extraction, Consented Location & Postgres Readiness
- **Local Extractor (`backend/app/ai/extractor.py`, `report_fields`)**: Deterministic local extraction (dates incl. relative & Hindi/Hinglish `kal`/`parso`, city/locality via `india_cities.json`, address, weapon with negation handling, relationship, children, injuries, contact) runs locally BEFORE PII redaction; only redacted text is sent to Jev.
- **Jev Choices**: Added `incident_recency` and `perpetrator_relationship` Choice questions (with offline estimates).
- **Field Review Endpoints**: `GET /api/reports/{id}/fields`, `PATCH /api/reports/{id}/fields/{fid}`, `POST /api/reports/{id}/re-extract` (owner/admin).
- **Consented Location**: Wizard Step 2 offers gazetteer autocomplete and optional `"Use my current area"` (coarse 2-decimal coords + offline nearest-city mapping) plus opt-in `"Share my exact location"` (`loc_precise` encrypted; revealed only via `POST /api/reports/{id}/reveal-precise-location` with `precise_location_viewed` audit).
- **Postgres Readiness**: Added `backend/scripts/db_check.py`, `docs/DATABASE.md`, `backend-postgres` job in `.github/workflows/ci.yml`, and `db_backend` / `encryption_enabled` on `/api/health`.

## Phase 8C: Auto-Assignment, Team Seed & Live Database Inspector
- **Auto-Assignment (`backend/app/assignment.py`)**: Pure `pick_assignee(candidates)` assigns new reports to eligible on-duty `case_handler`s by fewest open cases -> most solved (`closed`) -> least recently assigned -> lowest ID, with PostgreSQL `SELECT ... FOR UPDATE` row locking and metadata-only `auto_assigned` events.
- **Admin Controls**: `GET /api/admin/assignment-preview`, `POST /api/admin/auto-assign-unassigned`, `PATCH /api/admin/staff/{id}/availability`; Team & Workload UI shows `"Next case goes to"` and on-duty toggles. `"closed"` renders as `"Solved"` in staff UI.
- **Team & Case Seed (`backend/app/seed_team.py`)**: `DEMO_STAFF_PASSWORD=... python -m app.seed_team [--reset]` creates 18 handlers and ~180 realistic cases (3–8 open, 2–7 solved, deliberate open-count ties) through the real encryption/analysis pipeline (refused in `ENV=production`).
- **Live Database Inspector (`backend/app/routers/db_inspector.py`, `DataInspector.tsx`)**: Admin-only read-only inspector (`GET /api/admin/db/tables`, `/table/{name}`, `/activity`) with masked hash/salt columns (`[hidden]`), ciphertext previews, non-prod `"Decrypt for demo"`, and 3s metadata-only live activity feed.
- **Cloud Setup**: `backend/scripts/setup_db.py` (enforces `sslmode=require` on remote Postgres) and `docs/DEMO_DB.md` (8 Neon/Supabase SQL queries).

## Phase 9A: Message Triage, Explainable Priority, Linked Cases, Decision Trace & Support Cards
- **Message Triage (`backend/app/ai/message_triage.py`)**: Incoming reporter messages are PII-redacted and triaged (`new_danger_mentioned`, `wants_to_stop_or_withdraw`, `message_urgency`; live Jev -> offline -> unavailable). Sets `reports.message_attention=true` on urgent messages; cleared by owner reply or `POST /api/reports/{id}/acknowledge-messages`.
- **Explainable Priority (`backend/app/priority.py`)**: Pure `priority_score(case)` (40% risk, 25% Jev urgency, 20% SLA pressure, 10% attention flags, 5% reporter_updated). `GET /api/reports?sort=priority` powers the default Priority queue sort and Dashboard `"Today's focus"` card.
- **Linked-Case Suggestions (`backend/app/ai/case_linker.py`, `case_links`)**: Prefilters recent cases (`<=120` days) sharing city + relationship + weapon/recurring, scores `same_perpetrator_likely` using ONLY non-identifying structured fields, and surfaces `GET /api/reports/{id}/links` & `PATCH /api/reports/{id}/links/{lid}` (`confirmed | dismissed`).
- **Decision Trace (`risk_assessments`)**: Stores `input_sha256`, `redaction_counts`, `rules_version`, `thresholds`, and ordered `trace` steps; rendered in a collapsible `"Decision trace"` panel with `"Copy trace ID"`.
- **Reporter Support Card (`backend/app/support_cards.py`)**: `POST /api/reports/{id}/share-support-card` sends a static pathway-specific India helpline card (`message_type="resource_card"`) rendered on `TrackReport`.

## Phase 9B: Exports, In-App Evaluation & Calibration
- **Case Brief PDF (`backend/app/routers/exports.py`)**: `GET /api/reports/{id}/export/brief.pdf?mode=internal|shareable&scope=...` (`reportlab`, table-based). `shareable` requires granted `consent_records` for the scope (`409` otherwise, or admin `imminent_danger_override` with >=10 char reason) and excludes contact, precise location, notes, messages, and raw narrative.
- **Caseload & Admin Exports**: `GET /api/staff/me/caseload.csv|.xlsx`, `GET /api/admin/export/report.pdf`, `GET /api/admin/export/workbook.xlsx` (5 sheets: Summary, Workload, Cases, Decisions, Audit), `GET /api/admin/export/audit.csv`. All exports are audit-logged with metadata only.
- **In-App Evaluation (`backend/app/routers/evaluation.py`, `eval_runs`, `Evaluation.tsx`)**: `POST /api/admin/evaluation/run?provider=offline|live` evaluates `eval_dataset.json` (41 synthetic cases) without writing cases; `GET /api/admin/evaluation/latest`.
- **Calibration**: `GET /api/admin/calibration` bins live `immediate_danger` probabilities vs `HIGH` final band (`insufficient_data=true` when `< 20` live analyses).

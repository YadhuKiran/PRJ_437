# SafeReport (`PRJ_437`) — Current Status & Architecture

> Dense reference for AI context. Last verified: 2026-11-25.

## 1. Overview & Goal
- **What**: AI-assisted Domestic Violence Reporting Platform.
- **Core rule**: AI extracts risk indicators + routes review; **backend** scores deterministically; **humans** decide. Never auto-contacts police, never blocks report submission, never logs victim narratives.
- **Completion**: 100% of demo/MVP scope implemented (`PROGRESS.md`).

## 2. Tech Stack & Deployment
- **Backend**: Python, FastAPI, SQLAlchemy 2, Pydantic v2, PyJWT, Uvicorn (`backend/requirements.txt`).
- **Frontend**: React 18, TypeScript 5.5, Vite 5.4, Lucide (`frontend/package.json`).
- **DB**: SQLite default (`backend/dv_reports.db`) or PostgreSQL (`DATABASE_URL`). `database.py` falls back to SQLite if `DATABASE_URL` fails.
- **Hosting (Replit single-service)**: `.replit` -> `bash run_replit.sh` (`$PORT`, default `5000`). `app/main.py` serves prebuilt `frontend/dist` + SPA fallback + `/api/*`. `frontend/dist` is committed (no build at boot). `run_replit.sh` generates ephemeral `JWT_SECRET` if unset, sets `SEED_DEMO=1`, `AI_PROVIDER=jev`.

## 3. File & Folder Map
### Root (`PRJ_437/`)
- `.replit`, `replit.nix`, `run_replit.sh`: Replit CloudRun config + boot script.
- `README.md`: Setup, env vars, demo steps.
- `PROGRESS.md`: Feature checklist (100% complete).
- `CURRENT_STATUS.md`: This file.

### Backend (`backend/`)
- `requirements.txt`, `.env.example`, `dv_reports.db` (local SQLite).
- `app/main.py`: FastAPI init, CORS, routers, `/api/health`, static `frontend/dist` + SPA routing.
- `app/config.py`: Env loader (`DATABASE_URL`, `JWT_SECRET`, `JWT_EXPIRES_MINUTES=480`, `AI_PROVIDER=jev`, `JEV_API_KEY`, `JEV_AGENT_KEY`, `JEV_API_URL`, `JEV_MODEL=jev-latest`, `LLM_*`).
- `app/database.py`: Engine/session + SQLite fallback.
- `app/models.py`: ORM models (`User`, `Report`, `RiskAssessment`, `AuditLog`).
- `app/schemas.py`: Pydantic request/response + `AIAnalysisResult` validator schema.
- `app/auth.py`: PBKDF2-HMAC-SHA256 (200k iters), JWT HS256, RBAC `require_roles()`.
- `app/audit.py`: `audit()` writer (never stores narratives).
- `app/crypto.py`: `EncryptedText` SQLAlchemy `TypeDecorator` (Fernet field encryption + legacy plaintext fallback).
- `app/rate_limit.py`: `get_client_ip()` (`X-Forwarded-For` proxy-hop aware when `TRUST_PROXY` enabled) + login rate limit/timed lockout.
- `app/risk_engine.py`: Deterministic `calculate_risk(AIAnalysisResult) -> (score, level, reasons)`.
- `app/seed.py`: Idempotent seed for `admin`/`handler`/`viewer` + demo case `SR-45012` (`SEED_DEMO=1`).
- `app/ai/`:
  - `base.py`: `BaseAIProvider` + `get_provider()` (`jev` | `mock` | `llm`).
  - `jev_provider.py`: `JevProvider` + `verify_live()` (stdlib `urllib`, TypeSafe SystemOne `POST /v1/systemone`).
  - `mock_provider.py`: `MockProvider` (regex keyword extractor, offline).
  - `llm_provider.py`: `LLMProvider` (OpenAI-compatible JSON mode, stdlib `urllib`).
  - `validator.py`: `validate_ai_output()` normalizes/clamps AI JSON via Pydantic.
  - `fallback.py`: `fallback_analysis()` wraps `MockProvider` on provider failure.
- `app/routers/`:
  - `auth.py`: `/api/auth/*` (register, create-staff, login, me, change-password).
  - `reports.py`: `/api/reports/*` (submit, list paginated, public track, detail, status patch).
  - `ai_analysis.py`: `/api/reports/{id}/ai-analysis`, `/api/reports/{id}/override-risk`.
  - `ai_status.py`: `/api/ai/status`, `/api/ai/verify`.
  - `resources.py`: `/api/resources`, `/api/audit`.
- `scripts/calibrate.py`: Synthetic 5-case benchmark (`MockProvider` vs `JevProvider`).
- `tests/`: `test_risk_engine.py` (6 tests: boundaries 29/30/59/60, cap 100, demo 85/HIGH, empty LOW), `test_api.py` (8 tests: health, submit/track, RBAC, override, status workflow, pagination, password, ai-status).

### Frontend (`frontend/`)
- `vite.config.ts`: Port `5173`, proxies `/api` -> `http://localhost:8000`.
- `src/api.ts`: `api()` fetch wrapper, same-origin default (`VITE_API_URL=""`), attaches `Bearer` token from `localStorage`.
- `src/types.ts`: TS interfaces mirroring backend contracts.
- `src/tokens.css`, `src/styles.css`: Bento UI design tokens (navy/gray/white, muted green/amber/red risk colors).
- `src/App.tsx`: Mode switcher (`public` vs `staff`), routing state.
- `src/components/`: `ui.tsx` (BentoGrid/Card, StatCard, badges, ScoreBar, states), `TopNavigation.tsx`, `QuickExit.tsx`, `StepIndicator.tsx`, `CaseCard.tsx`, `AiRiskCard.tsx`.
- `src/pages/`:
  - Public: `Landing.tsx`, `ReportWizard.tsx` (4 steps: Incident->Details->Contact->Review), `TrackReport.tsx` (Case ID->status), `Resources.tsx`.
  - Staff: `StaffLogin.tsx`, `Dashboard.tsx`, `Cases.tsx` (risk filters + pagination), `CaseDetails.tsx` (AI card, override, status chips), `AuditLog.tsx` (admin), `Security.tsx` (AI status, live Jev verify, password change).

## 4. Database Schema (`models.py`)
- `users`: `id`, `username` (unique), `password_hash`, `salt`, `role` (`admin`|`case_handler`|`viewer`), `created_at`.
- `reports`: `id`, `case_id` (`SR-XXXXX` unique), `reporter_type` (`victim`|`anonymous`|`third_party`), `contact` (blank if anonymous), `safe_to_call`/`safe_to_text`/`safe_to_email` (bool), `best_time`, `location`, `incident_date`, `description` (never logged), `status` (`new`|`under_review`|`closed`), `created_at`.
- `risk_assessments`: `id`, `report_id` (FK unique), `risk_score`, `risk_level` (`LOW`|`MEDIUM`|`HIGH`|`UNAVAILABLE`), `abuse_types` (JSON), `threat_indicators` (JSON), `ai_summary`, `ai_available`, `ai_generated_at`, `human_override`, `override_reason`, `override_by` (FK), `override_at`.
- `audit_logs`: `id`, `actor_id`, `actor_role`, `action`, `report_id`, `details` (JSON, no narratives), `timestamp`.

## 5. API & RBAC Summary
| Endpoint | Auth / Role | Behavior |
|---|---|---|
| `GET /api/health` | Public | Returns `status`, `ai_provider`, `ai_model`, `jev_configured`, `jev_host`, `dev_secret` |
| `POST /api/reports` | Public | 10/min/IP rate limit; creates `SR-XXXXX` |
| `GET /api/reports/by-case/{case_id}` | Public | Returns `{case_id, status}` only |
| `GET /api/resources` | Public | Static 4-item hotline/safety list |
| `POST /api/auth/login` | Public | Returns JWT + `role` + `username` |
| `POST /api/auth/register` | Bootstrap only | Allowed only when `users` count == 0 |
| `POST /api/auth/create-staff` | `admin` | Creates staff user |
| `GET /api/auth/me` | Staff | Current user info |
| `POST /api/auth/change-password` | Staff | Updates salted PBKDF2 hash |
| `GET /api/reports?page=&page_size=` | All staff | Paginated, sorted `risk_score` desc |
| `GET /api/reports/{id}` | All staff | `viewer` omits `contact` & `description` |
| `PATCH /api/reports/{id}/status` | `admin`, `case_handler` | `new`->`under_review`->`closed`; `case_handler` forward-only, `admin` any |
| `POST /api/reports/{id}/ai-analysis` | `admin`, `case_handler` | Runs provider -> fallback -> `UNAVAILABLE`; clears prior override |
| `GET /api/reports/{id}/ai-analysis` | All staff | Reads stored `RiskAssessment` |
| `POST /api/reports/{id}/override-risk` | `admin`, `case_handler` | Saves `human_override`, `reason`, `override_by`, timestamp |
| `GET /api/ai/status` | All staff | Provider wiring + masked `key_hint` |
| `POST /api/ai/verify` | `admin`, `case_handler` | Live Jev test on narrative (no DB write) |
| `GET /api/audit` | `admin` | Latest 200 `AuditLog` rows |

## 6. AI Pipeline & Risk Engine
- **Flow**: `provider.analyze(text)` -> on error `fallback_analysis(text)` (`MockProvider`) -> on error store `UNAVAILABLE`. Validated via `validate_ai_output()` -> `calculate_risk()`.
- **Jev (`AI_PROVIDER=jev`)**: Local `MockProvider` extraction + 1 `POST /v1/systemone` call (4 questions: `immediate_danger` `noul` [0..1 prob], `urgency` `choice`, `support_pathway` `choice`, `needs_review` `noul`). Auto-selects host (`api.typesafe.ai` for `JEV_API_KEY`, `jev-agent.com/api` for `JEV_AGENT_KEY` / `jv_live_`). No key -> `jev-offline` (local extraction only; demo narrative still scores `85/100 HIGH`).
- **Deterministic Risk Weights (`risk_engine.py`)**:
  - Death threat: `+30` | Weapon: `+25` | Immediate danger: `+25` | Repeated pattern: `+15` | Stalking: `+10` | Tech monitoring: `+5` | Cap: `100`.
  - Levels: `0-29 LOW`, `30-59 MEDIUM`, `60-100 HIGH`.

## 7. Seed Credentials & Demo Case
- `admin` / `Admin123!` (`admin`)
- `handler` / `Handler123!` (`case_handler`)
- `viewer` / `Viewer123!` (`viewer`)
- Demo Case (`SEED_DEMO=1`): `SR-45012` ("He hit me yesterday and threatened to kill me. He keeps checking my phone and follows me.") -> `85/100 HIGH`.

## 8. Deliberate Omissions & Out-of-Scope
- **Omitted UI**: No tracking PIN (Case ID only), no evidence upload, no fake notification feed (bell = open HIGH-risk count), no dark mode.
- **Out of scope**: Chatbot, facial recognition, voice cloning, blockchain, auto police/legal decisions, auto case rejection, recommenders.

## 9. Env Vars
| Var | Default | Required | Notes |
|---|---|---|---|
| `DATABASE_URL` | SQLite | No | Postgres URL; fallback SQLite |
| `JWT_SECRET` | ephemeral | Prod: yes | Set in Secrets |
| `JWT_EXPIRES_MINUTES` | 480 | No | |
| `AI_PROVIDER` | `jev` | No | `jev`/`mock`/`llm` |
| `JEV_API_KEY` | - | No | TypeSafe host |
| `JEV_AGENT_KEY` | - | No | jev-agent host |
| `JEV_API_URL` | auto | No | |
| `JEV_MODEL` | `jev-latest` | No | |
| `LLM_API_URL` / `KEY` / `MODEL` | - | If `llm` | OpenAI-compatible |
| `SEED_DEMO` | 1 on Replit | No | Never in prod |
| `PORT` | 5000 | No | |
| `TRUST_PROXY` | false | Prod proxy: yes | Trust `X-Forwarded-For` only when true |
| `TRUSTED_PROXY_HOPS` | 1 | No | Proxy hops from right of `X-Forwarded-For` |
| `ENV` | development | Prod: yes | `production` refuses seed, default creds, ephemeral/weak `JWT_SECRET` |
| `FIELD_ENCRYPTION_KEY` | - | Prod: yes | Fernet key for `description`/`contact` |
| `RETENTION_DAYS` (planned) | off | No | |

## 10. Decisions Log (do NOT "fix")
- AI extracts only; backend scores; human decides. No auto police/rejection.
- Never block submission, even if AI fails -> `UNAVAILABLE`.
- Never log narratives (audit, app logs, Sentry).
- PBKDF2-SHA256 200k (stdlib, no extra dep). Bcrypt/argon2 optional upgrade.
- Case ID only tracking (simplicity). Passphrase planned (P2).
- `viewer` role never sees `contact`/`description`.
- No dark mode, evidence upload, chatbot (scope).
- `frontend/dist` committed for Replit no-build boot (replace via CI).

## 11. Known Issues & Git State (2026-11-25)
- `frontend/node_modules` missing `tsc` -> `npm install` in `frontend/`.
- `frontend/dist` prebuilt & committed for Replit boot.
- Replit SQLite may reset on redeploy.
- Legacy unencrypted rows remain readable via `EncryptedText` fallback; back up `FIELD_ENCRYPTION_KEY` safely (key loss = data loss).
- In-memory rate limiters (report submit + login lockout) reset on restart and are per-worker.
- Git: modified `backend/app/routers/reports.py`, `backend/tests/test_api.py`, `frontend/src/pages/CaseDetails.tsx`; deleted `REVIEWS`, `Review - 0`, `review/review-0`; untracked `CURRENT_STATUS.md`.

## 12. TODO / Roadmap (priority order, free-only)
### P0 — Security (before real use)
- [x] Encrypt `reports.description` + `reports.contact` at rest (`cryptography` Fernet, `FIELD_ENCRYPTION_KEY`, `EncryptedText` TypeDecorator).
- [x] Prod seed guard: `ENV=production` refuses `seed.py`, `SEED_DEMO=1`, default creds, and weak/default `JWT_SECRET`.
- [x] Login rate limit + lockout on `/api/auth/login` (5 fails/15 min/(IP+username) -> 15 min timed lockout + 15 fails/min/IP cap).
- [x] Fix client IP: `get_client_ip()` reads proxy-added `X-Forwarded-For` hop only when `TRUST_PROXY=1`; used by report rate limit (and login next).
- [ ] Persistent `JWT_SECRET` in Replit Secrets.
- [x] Add test verifying audit logs never store narratives.

### P1 — Persistence
- [ ] Free Postgres (Neon / Supabase / Aiven) via `DATABASE_URL` (external service setup at deploy).
- [x] Log warning when SQLite fallback triggers (`safereport.database` logger in `database.py`).
- [x] DB backup: scheduled `pg_dump` via GitHub Actions cron -> encrypted artifact (`.github/workflows/db-backup.yml`).

### P2 — Victim Safety
- [x] Quick Exit: `location.replace()` + `localStorage`/`sessionStorage` clear (`QuickExit.tsx`, `App.tsx`).
- [x] Neutral page title + favicon (`index.html`).
- [x] Safe-contact preference (`safe_to_call`, `safe_to_text`, `safe_to_email`, `best_time`) in `reports` + wizard step 3 + handler view.
- [x] Optional disguise landing via URL flag (`?disguise=1`, `DisguiseLanding.tsx`).
- [x] Tracking: 3-word random passphrase alongside Case ID (`tracking_passphrase_hash`, `TrackReport.tsx`).
- [x] Consent notice in wizard (AI analysis + human decision) + "Not an emergency service" banner.

### P3 — India Readiness
- [x] Update `/api/resources`: 112 (emergency), 181 (Women Helpline), 1091, NCW helpline (`7827-170-170 / 011-26942369`). Verify numbers before ship.
- [x] i18n: `frontend/src/i18n.ts` (`en`, `hi`, `kn`, `ta`).
- [x] DPDP Act 2023 notice + Privacy/Terms page + minor mandatory-reporting note (`PrivacyTerms.tsx`).

### P4 — AI (free-only)
- [x] Keep `MockProvider` as guaranteed-free baseline; add negation handling + Hindi/Hinglish terms (`mock_provider.py`).
- [ ] Free LLM via `LLMProvider` env vars: Groq / OpenRouter free / Gemini free (check data/training policies); Ollama local for privacy.
- [x] Tests: provider fail -> fallback -> `UNAVAILABLE`; `validate_ai_output()` clamps malformed JSON.

### P5 — Features
- [x] Admin-initiated staff password reset (`POST /api/auth/admin/reset-password` + `Security.tsx`).
- [x] Reporter withdraw via Case ID + passphrase (`POST /api/reports/by-case/{case_id}/withdraw` + `TrackReport.tsx`).
- [x] Retention: auto-delete closed cases after `RETENTION_DAYS` (`retention.py` + `POST /api/reports/admin/purge-expired`).
- [x] Accessibility: ARIA labels, skip-link, keyboard/semantic landmarks verified in UI tests.

### P6 — Quality & Ops
- [x] GitHub Actions CI: `unittest`, `npm ci`, `npm test`, `tsc`, `npm run build` (`.github/workflows/ci.yml`).
- [x] Tests: RBAC on all endpoints, pagination edges, audit leakage, fallback, retention, encryption (27 backend tests) + frontend Vitest + RTL (`app.test.tsx`).
- [x] Lint/format config: `backend/pyproject.toml` (`ruff`), `frontend/.prettierrc`.
- [x] Structured logging (no narratives: `logging_config.py`). Sentry free tier optional at deploy.
- [x] `Dockerfile` (multi-stage Node + Python, removes Replit lock-in).

### P7 — Review
- [ ] DV NGO / professional flow review + OWASP Top 10 check before real users.

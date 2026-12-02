# SafeReport (`PRJ_437`) — Comprehensive Project Report

> **Platform**: AI-Assisted Domestic Violence Reporting & Case Prioritization System  
> **Status**: Feature-complete (Phases 1–7), locally verified (41 backend tests + 7 frontend UI tests + production Vite build passing)  
> **Document Date**: 2026-12-02

---

## 1. Executive Summary & Core Philosophy

**SafeReport** (`PRJ_437`) is a privacy-first domestic violence reporting and staff case-management platform designed to help survivors submit incident reports safely—including anonymously—while helping authorized caseworkers prioritize urgent cases using explainable, human-overridable AI risk assessments.

### Foundational Safety & Architectural Principles
1. **AI Extracts, Backend Scores, Humans Decide**:
   - The AI layer has **one responsibility**: reading an unstructured incident narrative and extracting structured boolean/categorical risk indicators (e.g., whether a weapon, stalking, or death threat was mentioned) without inventing facts.
   - The **backend** computes the numeric risk score (`0–100`) and severity band (`LOW`, `MEDIUM`, `HIGH`) using a transparent, deterministic rule engine (`backend/app/risk_engine.py`).
   - **Authorized human staff** (`case_handler` or `admin`) review every case and can override the AI risk level with a mandatory written reason.
2. **Zero Autonomous Enforcement**:
   - The system **never** contacts police, triggers external disclosures, rejects a case, or takes any irreversible action automatically.
3. **Never Block Reporting**:
   - Public report submission (`POST /api/reports`) never runs AI inline and never fails if an AI provider is offline or misconfigured. If AI analysis fails during staff review, the system falls back to a deterministic offline analyzer (`MockProvider`) and, if that fails, records `UNAVAILABLE`.
4. **Zero Narrative Logging**:
   - Victim narratives (`description`), contact details (`contact`), and tracking passphrases are **never** written to application logs, structured JSON logs, or the `audit_logs` database table.

---

## 2. System Architecture & Deployment Model

SafeReport uses a clean **client–server architecture** that runs either as two separate dev servers locally or as a **single unified service** in production/Replit/Docker:

- **Frontend (`frontend/`)**: Single-Page Application (SPA) built with **React 18**, **TypeScript 5.5**, **Vite 5.4**, and **Lucide React** icons.
- **Backend (`backend/`)**: REST API built with **Python**, **FastAPI**, **SQLAlchemy 2.0**, **Pydantic v2**, **PyJWT**, and **cryptography** (Fernet), served by **Uvicorn**.
- **Single-Service Production Hosting (`backend/app/main.py`)**:
  - When `frontend/dist/` exists, FastAPI mounts `/assets` via `StaticFiles` and serves `index.html` at `/` and for any non-`/api/*` route (SPA fallback).
  - `frontend/src/api.ts` defaults `VITE_API_URL` to `""` (same-origin relative requests), eliminating hardcoded `localhost` URLs in production bundles.
- **Database Layer (`backend/app/database.py`)**:
  - Supports **PostgreSQL** via `DATABASE_URL` (recommended for production, e.g., Neon, Supabase, or Aiven free tiers) with `pool_pre_ping=True` and a 5-second connection timeout.
  - Falls back to **SQLite** (`sqlite:///./dv_reports.db`) if `DATABASE_URL` is unset or invalid, logging a `WARNING` via the `safereport.database` logger so boot never enters a crash loop.
- **Deployment Options**:
  - **Replit**: Configured via `.replit`, `replit.nix`, and `run_replit.sh`. Uses prebuilt `frontend/dist` for fast boot, skips `pip install` when dependencies are cached, and only generates an ephemeral `JWT_SECRET` / runs `SEED_DEMO=1` when `ENV` is not `production`.
  - **Portable Docker (`Dockerfile`)**: Multi-stage build using `node:20-alpine` to compile `frontend/dist` and `python:3.11-slim` to run `uvicorn app.main:app` on `$PORT` (default `8000`).

---

## 3. Complete Repository & File Structure

```text
PRJ_437/
├── .github/workflows/
│   ├── ci.yml                  # GitHub Actions CI: backend unittest + frontend npm test & build
│   └── db-backup.yml           # Weekly cron + manual pg_dump -> gzip -> AES-256 encrypted artifact
├── .replit                     # Replit CloudRun target & startup command
├── replit.nix                  # Nix environment packages
├── run_replit.sh               # Replit boot script (env guards, pip check, optional demo seed, uvicorn)
├── Dockerfile                  # Multi-stage Node 20 + Python 3.11 production container
├── README.md                   # Quickstart, demo flow, and Replit deployment guide
├── PROGRESS.md                 # Original MVP completion tracker
├── CURRENT_STATUS.md           # Token-efficient architecture & P0–P7 roadmap tracker
├── REPORT.md                   # This comprehensive project report
│
├── backend/
│   ├── requirements.txt        # fastapi, uvicorn, sqlalchemy, pydantic, python-dotenv, PyJWT, cryptography, psycopg2-binary
│   ├── pyproject.toml          # Ruff linter/formatter configuration
│   ├── .env.example            # Template for DB, JWT, ENV, proxy, Fernet, AI provider, and LLM keys
│   ├── dv_reports.db           # Local SQLite database file (created/used in dev)
│   ├── app/
│   │   ├── main.py             # FastAPI app, CORS, startup guards, retention hook, /api/health, static SPA hosting
│   │   ├── config.py           # Environment loading, Jev host selection, production config validation
│   │   ├── database.py         # SQLAlchemy engine/session builder, SQLite fallback, idempotent column migration
│   │   ├── models.py           # ORM models: User, Report, RiskAssessment, AuditLog
│   │   ├── schemas.py          # Pydantic request/response schemas & AIAnalysisResult contract
│   │   ├── crypto.py           # Fernet field-level encryption (EncryptedText TypeDecorator)
│   │   ├── auth.py             # PBKDF2-HMAC-SHA256 hashing, JWT HS256 tokens, RBAC dependencies
│   │   ├── audit.py            # AuditLog helper (strictly excludes victim narratives/contacts)
│   │   ├── rate_limit.py       # Proxy-aware client IP resolver + login rate-limit & timed lockout
│   │   ├── retention.py        # Closed-case retention purge logic (RETENTION_DAYS)
│   │   ├── logging_config.py   # Structured JSON logger with sensitive-key redaction
│   │   ├── risk_engine.py      # Deterministic 0–100 risk scorer and LOW/MEDIUM/HIGH classifier
│   │   ├── seed.py             # Idempotent demo user & SR-45012 seeder (blocked in ENV=production)
│   │   ├── ai/
│   │   │   ├── base.py         # BaseAIProvider abstract class & get_provider() factory
│   │   │   ├── jev_provider.py # TypeSafe SystemOne cloud integration + verify_live() + offline fallback
│   │   │   ├── mock_provider.py# Offline regex extractor with negation & Hindi/Hinglish support
│   │   │   ├── llm_provider.py # OpenAI-compatible JSON-mode LLM client (stdlib urllib)
│   │   │   ├── validator.py    # Pydantic normalizer/clamper for all AI outputs
│   │   │   └── fallback.py     # Fallback wrapper invoking MockProvider on primary provider failure
│   │   └── routers/
│   │       ├── auth.py         # /api/auth/* (register, create-staff, login, me, change-password, admin reset)
│   │       ├── reports.py      # /api/reports/* (submit, list, track, withdraw, detail, status, purge)
│   │       ├── ai_analysis.py  # /api/reports/{id}/ai-analysis & override-risk
│   │       ├── ai_status.py    # /api/ai/status & /api/ai/verify
│   │       └── resources.py    # /api/resources & /api/audit
│   ├── scripts/
│   │   └── calibrate.py        # Benchmark script comparing MockProvider vs live Jev on 5 synthetic cases
│   └── tests/
│       ├── test_risk_engine.py # 8 unit tests (risk boundaries, cap, MockProvider negation/Hindi, validator)
│       └── test_api.py         # 19 integration/API tests (auth, RBAC, audit, rate limits, encryption, retention)
│
└── frontend/
    ├── index.html              # Neutral title ("Local Info & Notes") & inline SVG favicon for survivor safety
    ├── package.json            # Scripts (dev, build, preview, test) & dependencies
    ├── tsconfig.json           # TypeScript configuration
    ├── vite.config.ts          # Vite dev server (:5173) with /api proxy -> :8000
    ├── vitest.config.ts        # Vitest + jsdom test configuration
    ├── .prettierrc             # Code formatting configuration
    ├── dist/                   # Prebuilt production bundle served by FastAPI
    └── src/
        ├── main.tsx            # React root mount
        ├── App.tsx             # Public/Staff mode router, emergency banner, disguise mode, state management
        ├── api.ts              # Fetch wrapper with same-origin default and Bearer token injection
        ├── types.ts            # TypeScript interfaces mirroring backend API contracts
        ├── i18n.ts             # Multilingual dictionary & helper (en, hi, kn, ta)
        ├── tokens.css          # Design system tokens (colors, spacing, radii, shadows, typography)
        ├── styles.css          # Global Bento UI styles, responsive grid, accessible focus states
        ├── __tests__/
        │   └── app.test.tsx    # 4 Vitest + React Testing Library UI & safety tests
        ├── components/
        │   ├── ui.tsx          # BentoGrid, BentoCard, StatCard, RiskBadge, StatusBadge, ScoreBar, states
        │   ├── TopNavigation.tsx # Mode-aware header, language selector, disguise toggle, high-risk bell
        │   ├── QuickExit.tsx   # Clears storage + location.replace('https://www.google.com')
        │   ├── StepIndicator.tsx # 4-step wizard progress bar
        │   ├── CaseCard.tsx    # Staff dashboard/list case summary card
        │   └── AiRiskCard.tsx  # Staff AI risk breakdown + human override form
        └── pages/
            ├── Landing.tsx     # Public hero ("You're in control."), privacy/support/emergency cards
            ├── ReportWizard.tsx# 4-step reporting flow with safe-contact preferences & AI consent checkbox
            ├── TrackReport.tsx # Case ID + passphrase status lookup & reporter self-withdrawal
            ├── Resources.tsx   # India-specific emergency & support helplines + server directory
            ├── PrivacyTerms.tsx# Privacy policy, DPDP Act 2023 notice, terms & minor reporting note
            ├── DisguiseLanding.tsx # Weather & daily notes cover page (?disguise=1)
            ├── StaffLogin.tsx  # Staff authentication page
            ├── Dashboard.tsx   # Staff Bento overview (stats, priority cases, risk chart, activity, security)
            ├── Cases.tsx       # Paginated, risk-filterable case list
            ├── CaseDetails.tsx # Full incident view, safe-contact prefs, status chips, AI breakdown
            ├── AuditLog.tsx    # Admin-only chronological audit timeline
            └── Security.tsx    # AI wiring status, live Jev test, password change, admin password reset
```

---

## 4. Database Design & Data Protection

All ORM models are defined in `backend/app/models.py` and work identically on SQLite and PostgreSQL.

- **Tables**: `users`, `reports` (with `assigned_to`, `assigned_at`, `first_response_at`, `sla_due_at`, `closed_reason`, `closed_at`), `risk_assessments` (with `jev_answers`, `jev_model`, `jev_source`, `jev_latency_ms`, `needs_review`, `review_reasons`, `attention_flag`), `audit_logs`, `case_events`, `case_notes` (`EncryptedText`), `referrals` (`notes` as `EncryptedText`), and `case_messages` (`EncryptedText`).
- **New Lifecycle & Admin Endpoints**: `POST /api/reports/{id}/claim`, `POST /api/reports/{id}/assign`, `GET`/`POST /api/reports/{id}/notes`, `GET`/`POST` & `PATCH` `/api/reports/{id}/referrals`, `GET`/`POST /api/reports/{id}/messages`, `GET /api/reports/{id}/timeline`, `GET`/`POST /api/reports/by-case/{case_id}/messages?passphrase=`, `GET /api/staff`, `GET /api/admin/workload`, `GET /api/admin/insights`, and `GET /api/admin/export.csv` (audit-logged).
- **Admin Pages**: `TeamWorkload.tsx` (handler workload table, unassigned case assignment, create staff, reset password) and `Insights.tsx` (deep-linking KPIs, Human oversight bar, Decision-model health, 14-day SVG volume chart, aggregate CSV export).
- **Additional Env Vars**: `JEV_MIN_CONFIDENCE` (default `0.6`), `SLA_HIGH_HOURS` (`2`), `SLA_MEDIUM_HOURS` (`24`), `SLA_LOW_HOURS` (`72`).
- **12 Jev Decision Questions**: Noul (`immediate_danger`, `weapon_access`, `strangulation_or_choking`, `children_involved`, `victim_self_harm_risk`, `escalation_recent`, `coercive_control`, `needs_review`), Choice (`urgency`, `support_pathway`, `suggested_next_step`), Score (`coercive_control_intensity`). All narratives pass through `ai/redactor.py` before leaving the backend.
- **What Happens Next Flow**: `Submitted` → `Caseworker assigned` (generic boolean, no staff names) → `Reviewed` → `Support options shared` (via `Safe contact` preferences or portal message thread) → `Closed` (mandatory `closed_reason`).

### 4.1 Tables

1. **`users`**
   - `id` (PK), `username` (unique, string 80), `password_hash` (string 256), `salt` (string 64), `role` (`admin` | `case_handler` | `viewer`), `created_at` (UTC timestamp).
2. **`reports`**
   - `id` (PK), `case_id` (unique, e.g. `SR-45012`), `reporter_type` (`victim` | `anonymous` | `third_party`).
   - **Encrypted at rest (`EncryptedText`)**: `contact` (blank if anonymous), `description` (victim narrative).
   - **Safe-contact preferences**: `safe_to_call`, `safe_to_text`, `safe_to_email` (booleans, `server_default=false`), `best_time` (string 100). All forced empty/`False` for `anonymous` reports.
   - **Metadata**: `location`, `incident_date`, `status` (`new` | `under_review` | `closed`), `created_at`.
   - **Tracking security**: `tracking_passphrase_hash` (string 128), `tracking_salt` (string 64).
3. **`risk_assessments`**
   - `id` (PK), `report_id` (FK -> `reports.id` with `ON DELETE CASCADE`, unique).
   - **AI output**: `risk_score` (int `0–100`), `risk_level` (`LOW` | `MEDIUM` | `HIGH` | `UNAVAILABLE`), `abuse_types` (JSON list), `threat_indicators` (JSON dict containing booleans, `key_indicators`, and `reasons`), `ai_summary` (text), `ai_available` (bool), `ai_generated_at`.
   - **Human override**: `human_override` (`LOW` | `MEDIUM` | `HIGH`), `override_reason`, `override_by` (FK -> `users.id`), `override_at`.
4. **`audit_logs`**
   - `id` (PK), `actor_id`, `actor_role`, `action`, `report_id`, `details` (JSON — strictly metadata such as `case_id`, `desc_chars`, `risk_score`, `provider`; **never** narratives or contacts), `timestamp`.

### 4.2 Field-Level Encryption (`backend/app/crypto.py`)
- `EncryptedText` is a SQLAlchemy `TypeDecorator` wrapping `Text`.
- **On write (`process_bind_param`)**: When `FIELD_ENCRYPTION_KEY` is configured, values are encrypted using `cryptography.fernet.Fernet` and stored with a `"fernet:"` prefix.
- **On read (`process_result_value`)**: Values starting with `"fernet:"` are decrypted transparently. Values without the `"fernet:"` prefix are returned as-is, providing seamless backward compatibility for legacy/demo unencrypted rows.
- **Production enforcement**: When `ENV=production`, `validate_encryption_key()` refuses application startup if `FIELD_ENCRYPTION_KEY` is missing or invalid.

### 4.3 Schema Migration & Data Retention
- **`ensure_report_columns()` (`backend/app/database.py`)**: Called on startup in `main.py` and in `seed.py` to idempotently `ALTER TABLE reports ADD COLUMN` for newly added columns (`safe_to_call`, `safe_to_text`, `safe_to_email`, `best_time`, `tracking_passphrase_hash`, `tracking_salt`) on existing SQLite or PostgreSQL databases.
- **`purge_expired_closed_reports()` (`backend/app/retention.py`)**: When `RETENTION_DAYS > 0`, deletes `closed` reports (and their `risk_assessments`) older than `RETENTION_DAYS` days on startup or via `POST /api/reports/admin/purge-expired`, recording only the deleted count in `audit_logs`.

---

## 5. Authentication, RBAC & Security Controls

### 5.1 Passwords & JWT
- **Hashing**: `PBKDF2-HMAC-SHA256` with `200,000` iterations and a `16`-byte random hex salt (`secrets.token_hex(16)`), implemented with Python's standard `hashlib` + `secrets`.
- **JWT**: `HS256` tokens (`PyJWT`) carrying `sub`, `uid`, `role`, and `exp` (default `JWT_EXPIRES_MINUTES=480`).

### 5.2 Role-Based Access Control (RBAC)
| Capability | Public | `viewer` | `case_handler` | `admin` |
|---|---|---|---|---|
| Submit / Track / Withdraw own report | Yes | — | — | — |
| View support resources | Yes | Yes | Yes | Yes |
| List reports (sorted by risk) & view AI status | — | Yes | Yes | Yes |
| View report `description`, `contact`, `safe_to_*`, `best_time` | — | **No** | Yes | Yes |
| Generate AI analysis / Override risk / Verify live Jev | — | **No** | Yes | Yes |
| Update case status forward (`new` -> `under_review` -> `closed`) | — | **No** | Yes | Yes |
| Reopen closed case | — | **No** | **No** | Yes |
| View `audit_logs`, create staff, reset staff password, purge retention | — | **No** | **No** | Yes |

### 5.3 Proxy-Aware IP Resolution & Rate Limiting (`backend/app/rate_limit.py`)
- **`get_client_ip(request)`**:
  - When `TRUST_PROXY` is `False` (default), ignores `X-Forwarded-For` completely to prevent header spoofing.
  - When `TRUST_PROXY=1`, reads `parts[-TRUSTED_PROXY_HOPS]` (default `1` hop from the right) so it selects the IP appended by the reverse proxy rather than a client-spoofed leftmost IP.
- **Public Report Rate Limit (`reports.py`)**: `10` submissions per `60` seconds per client IP (`429` on excess).
- **Login Rate Limit & Timed Lockout (`auth.py` + `rate_limit.py`)**:
  - **Per-`(ip, username)` timed lockout**: `5` failed login attempts within `15` minutes triggers a `15`-minute `429` lockout (automatically expires; cleared on successful login; scoped with IP so an attacker cannot globally lock out an admin).
  - **Per-IP failed-login cap**: `15` failed attempts per `60` seconds per IP returns `429` (legitimate successful logins from shared/VPN IPs are not penalized).
  - *Note*: Rate-limit state is in-memory (resets on restart, per-worker).

### 5.4 Production Guards (`ENV=production`)
When `ENV=production` (or `prod`), `validate_prod_config(db)` in `config.py` and `run_seed()` in `seed.py` enforce:
1. `seed.py` refuses to execute.
2. `run_replit.sh` skips ephemeral `JWT_SECRET` generation and skips `SEED_DEMO=1`.
3. Startup fails fast if `SEED_DEMO=1` is set, if `JWT_SECRET` is a dev default or `< 32` characters, if `FIELD_ENCRYPTION_KEY` is missing/invalid, or if any default demo credentials (`admin/Admin123!`, `handler/Handler123!`, `viewer/Viewer123!`) exist in `users`.

### 5.5 Structured Logging (`backend/app/logging_config.py`)
- Outputs JSON logs (`ts`, `level`, `logger`, `msg`) and automatically redacts any `description`, `contact`, `passphrase`, `password`, `old_password`, or `new_password` fields to `"[REDACTED]"`.

---

## 6. AI Pipeline & Deterministic Risk Engine

### 6.1 Provider Abstraction (`backend/app/ai/base.py`)
Controlled by `AI_PROVIDER` (`jev` default | `mock` | `llm`):
1. **`JevProvider` (`jev_provider.py`)**:
   - Runs local `MockProvider` extraction first so base indicators are grounded in the text.
   - If `JEV_API_KEY` or `JEV_AGENT_KEY` is set, makes one `POST /v1/systemone` request (via stdlib `urllib`) asking 4 bounded questions: `immediate_danger` (`noul` 0..1 probability), `urgency` (`choice`: low/moderate/high/critical), `support_pathway` (`choice`: emergency/shelter/medical/legal/counselling/general), and `needs_review` (`noul`).
   - Auto-selects host by key prefix (`api.typesafe.ai/v1/systemone` for TypeSafe keys, `jev-agent.com/api/v1/systemone` for `jv_live_...` keys) unless `JEV_API_URL` is explicitly set.
   - Without a key, runs offline (`jev-offline`) using local extraction alone.
2. **`MockProvider` (`mock_provider.py`)**:
   - Fully offline deterministic regex extractor.
   - Includes **negation handling** (e.g., `"never threatened"`, `"no weapon"`, `"did not hit"`, `"no stalking"`) so negated statements do not inflate risk.
   - Includes **Hindi/Hinglish keyword support** (e.g., `maara`, `peeta`, `dhamki`, `jaan se maar...`, `chaku`, `bandook`, `peecha`).
3. **`LLMProvider` (`llm_provider.py`)**:
   - OpenAI-compatible JSON-mode client (`LLM_API_URL`, `LLM_API_KEY`, `LLM_MODEL`), enabling free-tier providers (e.g., Groq, OpenRouter, Gemini OpenAI-compatible endpoint) or local Ollama via env vars.
4. **Validation & Fallback (`validator.py`, `fallback.py`, `routers/ai_analysis.py`)**:
   - `validate_ai_output()` clamps `key_indicators` to 10 items, filters `abuse_types` to the allowed vocabulary (normalizing `"phone monitoring"` -> `"technology monitoring"`), and validates via Pydantic `AIAnalysisResult`.
   - On primary provider exception, `fallback_analysis()` (`MockProvider`) runs; if both fail, `RiskAssessment` is saved with `risk_level="UNAVAILABLE"` and `ai_available=False`.

### 6.2 Deterministic Risk Engine (`backend/app/risk_engine.py`)
`calculate_risk(ai: AIAnalysisResult) -> tuple[int, str, list[str]]` computes the score solely from validated indicators:

| Risk Indicator | Weight |
|---|---|
| Explicit death threat (`threat_detected` + death/kill/threat indicator) | `+30` |
| Weapon mentioned (`weapon_mentioned`) | `+25` |
| Immediate danger (`immediate_danger`) | `+25` |
| Repeated pattern (`recurring_incident`) | `+15` |
| Stalking (`stalking_detected`) | `+10` |
| Technology / phone monitoring | `+5` |
| **Maximum Score (capped)** | **100** |

**Severity Bands**: `0–29` = `LOW` · `30–59` = `MEDIUM` · `60–100` = `HIGH`.

---

## 7. Complete API Reference

| Method & Path | Auth / Role | Purpose |
|---|---|---|
| `GET /api/health` | Public | Health check + active `ai_provider`, `ai_model`, `jev_configured`, `jev_host`, `dev_secret` |
| `GET /api/resources` | Public | Returns India emergency & support helpline directory |
| `POST /api/reports` | Public (10/min/IP) | Submits report; returns `{id, case_id, status, passphrase}` |
| `GET /api/reports/by-case/{case_id}?passphrase=` | Public | Returns `{case_id, status}` only if Case ID & passphrase match (else `404`) |
| `POST /api/reports/by-case/{case_id}/withdraw` | Public | Verifies Case ID + passphrase; closes report & clears `contact`/`description` |
| `POST /api/auth/register` | Bootstrap only | Registers first user only (`users` count == 0) |
| `POST /api/auth/login` | Public (rate-limited) | Authenticates staff; returns `{access_token, role, username}` |
| `GET /api/auth/me` | Any staff | Returns current user `{username, role, id}` |
| `POST /api/auth/change-password` | Any staff | Updates own password (requires current password, min 8 chars) |
| `POST /api/auth/create-staff` | `admin` | Creates new staff account (`admin`, `case_handler`, `viewer`) |
| `POST /api/auth/admin/reset-password` | `admin` | Resets any staff user's password (audit-logged without password) |
| `GET /api/reports?page=&page_size=` | All staff | Paginated report list sorted by `risk_score` desc (uses `load_only`, no narrative decrypt) |
| `GET /api/reports/{id}` | All staff | Full detail for `admin`/`case_handler`; omits `description`, `contact`, `safe_to_*`, `best_time` for `viewer` |
| `PATCH /api/reports/{id}/status` | `admin`, `case_handler` | Updates status (`new` -> `under_review` -> `closed`; only `admin` can reopen) |
| `POST /api/reports/admin/purge-expired` | `admin` | Triggers `RETENTION_DAYS` purge of expired closed cases |
| `POST /api/reports/{id}/ai-analysis` | `admin`, `case_handler` | Runs AI provider -> fallback -> `UNAVAILABLE`; computes deterministic risk score |
| `GET /api/reports/{id}/ai-analysis` | All staff | Retrieves stored `RiskAssessment` |
| `POST /api/reports/{id}/override-risk` | `admin`, `case_handler` | Records `human_override` (`LOW`/`MEDIUM`/`HIGH`), `reason` (min 5 chars), `override_by`, timestamp |
| `GET /api/ai/status` | All staff | Shows active provider wiring & masked `key_hint` |
| `POST /api/ai/verify` | `admin`, `case_handler` | Runs live Jev check on supplied/demo narrative without DB writes |
| `GET /api/audit` | `admin` | Returns latest 200 `AuditLog` entries |

---

## 8. Frontend Design, Victim Safety & India Readiness

### 8.1 Victim-Facing Safety Features
- **Quick Exit (`QuickExit.tsx`)**: Persistent floating button on public views that clears `localStorage` and `sessionStorage` and redirects via `window.location.replace('https://www.google.com')` so no back-button history remains.
- **Neutral Browser Identity (`index.html`)**: Uses neutral title `Local Info & Notes` and a neutral SVG circle favicon to avoid exposing "domestic violence" in browser tabs/bookmarks.
- **Disguise Mode (`DisguiseLanding.tsx`)**: Activated via `?disguise=1` URL parameter or the `Disguise view` header button; displays an innocuous weather & weekly checklist page with a discreet `Open support portal` exit button.
- **Emergency Disclaimer Banner (`App.tsx`)**: Persistent `role="note"` banner on all public views stating the platform is not an emergency service and linking `112` / `181`.
- **4-Step Report Wizard (`ReportWizard.tsx`)**:
  1. *Incident*: Narrative input (min 10 chars).
  2. *Details*: Reporter type (`victim`, `anonymous`, `third_party`), optional location & date.
  3. *Contact*: Optional contact + **Safe-contact preferences** (`Safe to call`, `Safe to text`, `Safe to email`, `Best time to contact`), automatically hidden when `anonymous`.
  4. *Review*: Summary + **mandatory AI-analysis & human-decision consent checkbox** before submission.
  - Confirmation screen displays both the **Case ID** (`SR-XXXXX`) and the **3-word tracking passphrase**.
- **Track & Withdraw (`TrackReport.tsx`)**: Requires both Case ID and passphrase to view the 3-stage status timeline (`Submitted` -> `Under Review` -> `Resolved / Closed`), with a **Withdraw report** button.
- **India Helplines (`Resources.tsx`)**: Displays **112** (Emergency), **181** (Women Helpline), **1091** (Women Police Helpline), and **NCW** (`7827-170-170` / `011-26942369`).
- **Multilingual UI (`i18n.ts`)**: Language switcher in `TopNavigation` supporting **English (`en`)**, **Hindi (`hi`)**, **Kannada (`kn`)**, and **Tamil (`ta`)**.
- **Privacy & Terms (`PrivacyTerms.tsx`)**: Explains encryption at rest, no narrative logging, India DPDP Act 2023 rights (consent, withdrawal, retention), and mandatory-reporting considerations for minors.

### 8.2 Staff Workspace (Bento UI)
- **Design System (`tokens.css`, `styles.css`, `ui.tsx`)**: Deep navy + neutral gray + white Bento cards, muted green/amber/red risk badges, 12-column responsive grid, skip-to-content link, `focus-visible` outlines, and `prefers-reduced-motion` support.
- **Pages**: `StaffLogin`, `Dashboard` (KPI stats, priority cases, CSS risk distribution chart, real audit activity for admins, security status card), `Cases` (risk filters + pagination), `CaseDetails` (AI breakdown, human override form, status workflow chips, safe-contact preferences), `AuditLog` (admin-only), and `Security` (AI wiring, live Jev verification, password change, admin staff password reset).

---

## 9. Testing, CI/CD & Operations

### 9.1 Automated Test Coverage
- **Backend (`backend/tests/`, 27 tests passing)**:
  - `test_risk_engine.py` (8 tests): Boundary scores (`29/30`, `59/60`), score cap (`100`), canonical demo narrative (`85/HIGH`), empty narrative (`LOW`), `MockProvider` negation handling & Hindi/Hinglish detection, and `validate_ai_output()` clamping/error handling.
  - `test_api.py` (19 tests): Health endpoint, report submit + passphrase-protected tracking, AI generate/read/override RBAC, report detail RBAC (`viewer` restriction), status workflow transitions, pagination clamping, password change & admin reset, AI status, audit log leakage verification (sentinels never appear in `GET /api/audit`), `X-Forwarded-For` proxy-hop IP helper, login rate limiting & timed lockout, `ENV=production` boot/seed guards, Fernet field encryption + legacy plaintext fallback, SQLite fallback warning logging, safe-contact preferences, reporter withdrawal & retention purge, AI fallback chain (`provider -> mock -> UNAVAILABLE`), India resources, and full endpoint RBAC.
- **Frontend (`frontend/src/__tests__/app.test.tsx`, 4 tests passing)**:
  - Landing emergency banner, skip-link, and Quick Exit presence.
  - `QuickExit` clearing `localStorage`/`sessionStorage` and calling `location.replace`.
  - `ReportWizard` 10-char minimum and required AI consent checkbox.
  - `DisguiseLanding` rendering and exit callback.

### 9.2 CI/CD, Backups & Tooling
- **`.github/workflows/ci.yml`**: Runs backend `unittest` (`pip install -r requirements.txt httpx`) and frontend `npm ci`, `npm test`, and `VITE_API_URL="" npm run build` on pushes/PRs.
- **`.github/workflows/db-backup.yml`**: Weekly Sunday `02:00 UTC` cron + manual trigger that runs `pg_dump`, compresses with `gzip`, encrypts with AES-256 (`openssl` + `BACKUP_PASSPHRASE`), and uploads a 30-day artifact (skips cleanly if secrets are unset).
- **Lint/Format Configs**: `backend/pyproject.toml` (`ruff`) and `frontend/.prettierrc`.

---

## 10. Configuration, Demo Seed & Pre-Deployment Checklist

### 10.1 Environment Variables
| Variable | Default | Required in Prod | Description |
|---|---|---|---|
| `DATABASE_URL` | `sqlite:///./dv_reports.db` | Recommended | PostgreSQL URL (Neon/Supabase/Aiven); falls back to SQLite with warning |
| `ENV` | `development` | **Yes** (`production`) | Enables prod guards (refuses seed, default creds, weak JWT, missing Fernet key) |
| `JWT_SECRET` | dev default / ephemeral | **Yes** (≥32 chars) | HMAC-SHA256 signing key for staff JWTs |
| `JWT_EXPIRES_MINUTES` | `480` | No | Staff session lifetime in minutes |
| `FIELD_ENCRYPTION_KEY` | empty | **Yes** | 32-byte url-safe base64 Fernet key for `description` & `contact` |
| `TRUST_PROXY` | `false` | Behind proxy (`1`) | Enables `X-Forwarded-For` parsing in `get_client_ip()` |
| `TRUSTED_PROXY_HOPS` | `1` | No | Number of trusted reverse-proxy hops from right of `X-Forwarded-For` |
| `RETENTION_DAYS` | `0` (off) | Optional | Auto-purges `closed` reports older than N days |
| `AI_PROVIDER` | `jev` | No | `jev` (offline-safe without key) \| `mock` \| `llm` |
| `JEV_API_KEY` / `JEV_AGENT_KEY` | empty | No | Live TypeSafe SystemOne / jev-agent key |
| `JEV_API_URL` / `JEV_MODEL` | auto / `jev-latest` | No | Explicit Jev host / model pin |
| `LLM_API_URL` / `LLM_API_KEY` / `LLM_MODEL` | empty / `gpt-4o-mini` | If `AI_PROVIDER=llm` | OpenAI-compatible endpoint (Groq, OpenRouter, Gemini, Ollama) |
| `SEED_DEMO` | `1` in non-prod Replit | **Never** (`0`/unset) | Seeds demo accounts + `SR-45012` |
| `PORT` | `5000` (Replit) / `8000` | No | HTTP listen port |

### 10.2 Demo Credentials & Canonical Case (Dev/Demo Only)
- **Staff accounts** (`python -m app.seed`): `admin` / `Admin123!` (`admin`), `handler` / `Handler123!` (`case_handler`), `viewer` / `Viewer123!` (`viewer`).
- **Demo case** (`SEED_DEMO=1`): `SR-45012` — *"He hit me yesterday and threatened to kill me. He keeps checking my phone and follows me."* -> scores **85/100 HIGH**.

### 10.3 Remaining External Actions Before Real-World Launch
1. Provision managed PostgreSQL (`DATABASE_URL`) and configure `ENV=production`, `JWT_SECRET`, `FIELD_ENCRYPTION_KEY` (backed up securely), and `TRUST_PROXY=1` in host secrets.
2. Verify all India helpline numbers (`112`, `181`, `1091`, NCW) and review DPDP Act 2023 / minor mandatory-reporting text with a legal/DV NGO advisor.
3. Run an interactive `axe` accessibility audit and OWASP Top 10 review on the deployed instance.
4. Explicitly out of scope (never add): AI chatbot, facial recognition, voice cloning, blockchain, automatic police notification, automatic legal decisions, automatic case rejection, recommendation systems.

---

## 11. Phase 8A: Case Actions, Consent Gate, Information Requests & Reporter Self-Service
- **Next-Steps Playbook (`backend/app/playbooks.py`, `case_tasks`)**: On first decision-support generation, SafeReport populates pathway-specific tasks (`emergency`, `shelter`, `medical`, `legal`, `counselling`, `general`) if a case has no tasks yet. Staff manage tasks (`todo | done | skipped`) and follow-up timestamps (`reports.follow_up_at`), surfaced in the `"Follow-ups due"` triage queue tab.
- **Consent Gate (`consent_records`)**: Records reporter consent per scope (`police | shelter | legal | medical | other`) with encrypted notes. `POST /api/reports/{id}/referrals` blocks `police` referrals (`409`) unless `police` consent is `granted` or `imminent_danger_override=true` with a documented reason (>= 10 chars).
- **Information Requests (`info_requests`)**: Staff request specific missing fields (`location`, `incident_date`, `contact`, `safe_channels`, `details`); creating a request posts a staff portal message, sets `first_response_at`, and shows an `"Update Requested"` prompt in `TrackReport`.
- **Reporter Self-Service (`report_revisions`)**: `GET/PATCH /api/reports/by-case/{case_id}/details?passphrase=` lets reporters view details behind a `"Show my report"` toggle (2-minute idle auto-hide) and update fields while the case is open (`409` if closed). Edits record encrypted `ReportRevision` diffs, auto-answer matching open `InfoRequest`s, set `reports.reporter_updated=true`, and mark `risk_assessments.stale=true` without auto-re-running AI.

---

## 12. Phase 8B: Structured Extraction, Consented Location & PostgreSQL Readiness
- **Deterministic Local Extraction (`backend/app/ai/extractor.py`, `report_fields`)**: Runs on raw narrative locally before PII redaction (`redact_pii`) so extracted contact details never leave the backend. Extracts relative & Hindi/Hinglish dates, Indian cities/localities (`data/india_cities.json`), addresses, weapon types (reusing negation rules), perpetrator relationship, children present, injuries, and contact info, storing only encrypted values and character offsets.
- **Jev Choice Additions**: Added `incident_recency` and `perpetrator_relationship` to `QUESTIONS_BATCH_2` and `_offline_estimates()`.
- **Consented Location**: Wizard Step 2 supports gazetteer autocomplete and optional `navigator.geolocation` rounded to 2 decimals (`loc_lat_coarse`, `loc_lon_coarse`) mapped offline to `loc_city`, with a separate opt-in encrypted `loc_precise` field revealed only by owner/admin (`POST /api/reports/{id}/reveal-precise-location`, audited as `precise_location_viewed`).
- **PostgreSQL & Operations**: Added `backend/scripts/db_check.py`, `docs/DATABASE.md` (Mermaid ER diagram, data classification, backup/restore, key management, retention), `backend-postgres` CI service job, and `db_backend` + `encryption_enabled` in `/api/health`.

---

## 13. Phase 8C: Auto-Assignment, Team Seed & Live Database Inspector
- **Auto-Assignment Engine (`backend/app/assignment.py`)**: Assigns incoming reports in a best-effort `try/except` block after commit (with `SELECT ... FOR UPDATE` on PostgreSQL) using `pick_assignee`: fewest open cases -> most solved -> least recently assigned -> lowest ID, among active on-duty `case_handler`s.
- **Demo Team Seed (`backend/app/seed_team.py`)**: Seeds 18 handlers and ~180 cases from 32 English/Hinglish templates through the real encryption/AI/risk/audit pipeline, with deliberate open-count ties to demonstrate tie-breaking (`ENV=production` blocked).
- **Live Database Inspector (`backend/app/routers/db_inspector.py`, `DataInspector.tsx`)**: Admin-only read-only demonstration view showing table counts, `fernet:` ciphertext previews, `[hidden]` masking for password/passphrase hashes & salts, non-prod `"Decrypt for demo"` (audit-logged), and a 3-second metadata-only live activity feed.
- **Cloud Postgres Setup**: `backend/scripts/setup_db.py` and `docs/DEMO_DB.md`.

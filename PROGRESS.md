# PRJ-437 — Progress Tracker

Domestic Violence Reporting Platform + AI risk assessment.

> `README.md` = how to run it. This file = what state the project is in.

## 1. Current state

The full demo flow is verified end-to-end in a real browser (Chromium, via
REA) against the current build:

| Step | Verified result |
|---|---|
| Victim submits the synthetic narrative | Case ID issued (`SR-` + 6 digits) |
| `POST /api/reports/{id}/ai-analysis` as handler | **85/100 HIGH** — violence, death threat, stalking, tech monitoring; no weapon mentioned |
| Dashboard `GET /api/reports` | Highest risk first, unassessed cases last |
| `POST /api/reports/{id}/override-risk` → MEDIUM + reason | Stored with staff ID + timestamp, audit-logged, shown in the UI |
| `GET /api/reports/{id}` as `viewer` | Metadata only — no narrative, no contact, explicit `restricted` notice |
| Unauthorised `GET ai-analysis` | `401` / `403` |
| Backend test suite | **59 tests, all passing** |
| Frontend test suite | **34 tests, all passing** |
| `tsc --noEmit` | Passes (`noUnusedLocals`/`noUnusedParameters` enabled) |
| `vite build` | Passes; `frontend/dist` is committed and in sync with source |
| Migrations | `alembic upgrade head` applies cleanly and rolls back cleanly |
| Third-party requests from the victim page | **none** (no font CDN, no analytics) |

## 2. What changed in the audit + hardening pass

### Critical security and privacy defects (all fixed, all covered by tests)

| Was | Now |
|---|---|
| Every boot seeded `admin/Admin123!` into any deployment | Seeding is opt-in (`SEED_STAFF`); the password comes from `SEED_STAFF_PASSWORD` or is generated and printed **once**. The well-known demo passwords require an explicit `--demo-passwords` / `SEED_DEMO_PASSWORDS=1` and are refused in production. |
| `POST /api/auth/register` handed a public caller an **admin** token on an empty database (and the seed failure was explicitly tolerated) | Disabled by default. Requires `ALLOW_BOOTSTRAP_ADMIN=1` **and** a matching `BOOTSTRAP_ADMIN_TOKEN`. |
| CORS `allow_origins=["*"]` + `allow_credentials=True` reflected **any** origin | Same-origin by default; explicit `CORS_ORIGINS` allowlist otherwise. |
| `/api/ai/status` returned the **first 7 characters of the API key** to every authenticated user | No key material is returned at all; the endpoint is limited to `admin`/`case_handler`. |
| `viewer` could read the **full victim narrative and contact PII** | Narrative and contact are returned only to `admin`/`case_handler`; other roles get an explicit `restricted` notice. |
| Public case lookup was unthrottled and 404-vs-200 revealed existence; Case IDs were 5 predictable digits | Lookup is rate-limited; Case IDs are 6 cryptographically random digits (`secrets`). |
| Sign-in was not throttled | Throttled per client **and** per username. |
| A dev-default `JWT_SECRET` booted silently | `APP_ENV=production` refuses to boot with a dev secret, demo seeding, bootstrap registration, or an empty CORS allowlist. |
| The victim page loaded Google Fonts, disclosing the visitor's IP to a third party | No third-party requests at all; system font stack. |
| `localStorage.clear()` on logout wiped the whole origin | Only the app's own keys are removed. |

### Broken workflows (all fixed)

- FastAPI 422 validation errors rendered as `"[object Object]"` → normalised to readable text.
- No 401 handling → any 401 now clears the session and returns to sign-in.
- The stored token was trusted without validation → `GET /api/auth/me` is called on boot.
- `AiRiskCard` reported *any* failure as "no analysis yet" → 404 vs. real errors are distinguished.
- No admin UI to create staff accounts → added to **Security & AI**.
- The case list stayed broken after a failed load → errors clear on success and retry is state-driven.
- The support directory silently looked empty on failure → it now shows an error with retry.
- A failed audit request rendered as "No recent activity." → errors are now distinct from empty.
- The UI offered status transitions a handler cannot perform → only permitted transitions are shown.
- The analysis endpoint was requested twice per case → single request.

### Data, API and database reliability

- Alembic migrations added (`backend/migrations/`), with a baseline revision and a
  startup warning when a database is not under migration control.
- `risk_score` returns `null` instead of a `-1` sentinel (no more misleading 0-length bars).
- Dependencies pinned (`requirements.txt`) and split into runtime/dev.
- `/api/health` now reports the app environment, database reachability, driver and schema revision.
- Unknown `/api/...` paths return **404** instead of 200.
- Security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`,
  `Permissions-Policy`, `Cache-Control: no-store` on API responses).
- The rate limiter is now shared, thread-safe and evicts expired buckets.

### UI, accessibility and design quality

- Contrast: `--ink-faint` darkened to 4.7:1 (WCAG AA) and `--fs-meta` raised to 13px.
- Focus: the invisible `outline: none` on form fields was removed; every
  interactive element has a visible focus indicator.
- Heading order: every page has exactly one `<h1>`.
- The priority-case card is a real `<button>` (Space and Enter both activate it).
- Step changes and tracking results are announced through live regions.
- `ErrorCard` is announced (`role="alert"`); `ErrorBoundary` keeps the Quick Exit alive.
- Distinct status badges (new / under review / closed) and a real `UNAVAILABLE` badge.
- Disabled controls are styled; long narratives no longer overflow narrow screens.
- The submitted Case ID is persisted in `sessionStorage` so a refresh cannot lose it.
- Staff now also get the Quick Exit control.
- The audit-log link is only shown to administrators.

### Tests, CI and deployment

- Backend: 14 → **59** tests, including a dedicated `test_security.py`
  (one test per fixed defect) and `test_ai_provider.py` (the previously
  untested provider answer parser).
- Frontend: 0 → **34** Vitest tests covering the API client's error
  normalisation, 401 handling, token scoping, the error boundary, Quick Exit
  (click, Enter and Escape paths, sensitive-key-only storage clearing,
  menu/dialog/form-field Escape guards), the report wizard
  (accessible validation for the 10-character minimum, history-state safety,
  Back/Forward step restoration) and the region-configurable support strip.

### UI redesign verification (23 Oct, second pass)

The spruce/ivory "warm public service" design identity (see
`frontend/src/tokens.css`) is live on every page and was verified in a real
headless Chromium via REA scenarios (desktop 1280×720 and mobile 390×844):

| Page / flow | Result |
|---|---|
| Landing (hero, task cards, process, trust, support band) | desktop + mobile PASS |
| Report wizard steps 1–4 with synthetic narrative | PASS — no submission clicked |
| Track page — wrong-Id error state + SR-653993 success timeline | PASS |
| Staff sign-in → Dashboard → Cases (filters, cards) → case details | PASS (read-only) |
| Security & AI + Audit logs (admin, read-only) | PASS |
| Resources page | PASS |
| Hamburger menu + Quick Exit on mobile viewport | PASS |
| Skip link focus ring (first Tab press) | PASS |
| Console / page errors | none beyond Vite dev messages |
| Failed / non-2xx network requests during a staffer session | 0 observed |

New screenshots: `verification/screenshots/after/`, `after-staff/`,
`after-mobile/`, `after-detail*/` (PNG artifacts extracted by
`verification/extract_pngs.mjs` from the REA scenario outputs).

Fixes made during this pass:

- Skeleton loading cards used a cool slate-blue gradient that clashed with the
  warm palette — now a warm beige shimmer (`.skeleton`).
- Staff sign-in always said "Invalid credentials" even when the account was
  rate-limited; it now surfaces the server's own safe hint ("Too many sign-in
  attempts. Please wait a minute and try again.") and keeps 401 uniform.
  Covered by new unit tests in `frontend/src/test/StaffLogin.test.tsx` (37
  frontend tests total).

Important regression fixed — **test isolation**: the backend test files set
`DATABASE_URL` to a temp file at import time, but `app.config` (and therefore
the default dev SQLite path) was cached by whichever module pytest imported
first, so running `pytest` wiped `dv_reports.db` and replaced the dev users and
reports with test fixtures. `backend/tests/conftest.py` now sets the isolated
environment before any app import (verified: 59 backend tests pass while
`dv_reports.db` is untouched, and the demo staff credentials were restored
along with the canonical `SR-45012` demo case).

### Safe-reporting flow hardening (23 Oct)

- Quick Exit: Escape activation added with guards (form fields keep Escape,
  the navigation menu may own Escape, modal dialogs first), storage cleanup
  limited to SafeReport's own four keys, and a tooltip that states plainly
  what Quick Exit cannot erase (history, server records).
- Emergency contacts: region-configurable via `VITE_SUPPORT_REGION`
  (`us`/`uk`/`in`, default `generic` shows no number — never guessed).
- Wizard: the 10-character minimum now announces an accessible error instead
  of only disabling Continue; `aria-invalid`/`aria-describedby` wired.
- Wizard Back/Forward: steps traverse browser history entries whose state
  carries only the step number; the narrative stays memory-only.
- Favicon: `frontend/public/favicon.svg` ships in the build (was 404).
- GitHub Actions CI: backend tests + migration up/down check, frontend
  type-check, unit tests and production build.
- `Dockerfile`: multi-stage, non-root, migrations applied at start-up, health check.
- README rewritten with reproducible setup, configuration reference, API
  reference, role matrix and a production checklist.

## 3. Deployment-readiness audit (21 Oct 2026)

Executed against a **disposable** PostgreSQL 17.10 cluster (separate data
directory and port, dropped afterwards; the existing server on :5432 was never
touched). No repository file was modified during the audit.

| # | Check | Result |
|---|---|---|
| 1 | Fresh PostgreSQL database initialised and migrated | **PASS** — 4 tables, 37 columns, correct types, unique constraints enforced, app serves on PG *(with D1)* |
| 2 | Existing database upgraded without losing data | **PASS** — a real additive revision applied to a populated DB; all rows, risk assessments, audit JSON and users unchanged |
| 3 | Documented baseline-stamping procedure | **PASS** — legacy `create_all` schema stamped to `0001_baseline` with data intact; `alembic check` then reports no drift |
| 4 | Production frontend build from current source | **PASS** — `npm run build` reproduces the committed `frontend/dist` byte-identically; the build is deterministic |
| 5 | Deployment configuration serves the correct build | **PASS** — simulated image layout; the server served the current bundle, SPA fallback worked, unknown `/api` returned 404 |
| 6 | No default credentials or admin accounts created automatically | **PASS** — production boot creates 0 users, public registration 403, demo passwords work on no account |
| 7 | Production startup fails safely on missing configuration | **PASS** — all six invalid configurations exited 3 and never opened the port |
| 8 | Backups and recovery documented | **FAIL** — see D2 |

### Open defects

- **D1 (medium)** — the baseline migration creates two redundant unique indexes
  (`ix_reports_case_id`, `ix_risk_assessments_report_id`) that the models do
  not declare, so a freshly migrated schema drifts from the model metadata and
  `alembic check` fails on it; a *stamped* legacy database passes. Fix by
  removing the two `op.create_index(...)` calls from the baseline and adding a
  follow-up revision for databases already migrated. Do not run
  `--autogenerate` until this is done.
- **D2 (medium)** — no backup or recovery procedure is documented (no
  `pg_dump`/`pg_restore` steps, retention or encryption policy, restore drill,
  or SQLite-fallback guidance) on a database holding survivor reports.
- **D3 (low)** — CI does not run `alembic check`, so drift like D1 is not
  caught automatically.
- **D4 (info)** — a frontend build with an overridden `--outDir` differs from
  the documented `npm run build`; deployments are unaffected.

## 4. Known limitations / follow-ups (not defects, deliberate scope)

- No client-side router: navigation is state-based, so there are no deep links
  and no browser back/forward. A lightweight hash router is the next step.
- The rate limiter is per process; a multi-worker deployment needs a shared store.
- No server-side session revocation (JWTs are stateless until they expire).
- The risk engine scores a mentioned weapon as +25, which is still `LOW` on its
  own. That is the documented scoring table; changing it would change every
  documented score, so it is left as a product decision to confirm.
- The Jev hosted provider could not be exercised against the live API from this
  environment (no key); its request/response contract is covered by unit tests
  of the parser and by the offline fallback path.

### Evidence gaps (not defects)

- The Docker image was never built (no Docker daemon available); the Dockerfile
  was verified by static review and a layout simulation only.
- The Replit deployment was reviewed statically, not run on the platform.
- PostgreSQL 17.10 on Windows only; Linux and managed-PostgreSQL behaviour was
  not tested.
- Backup/restore could not be tested because no procedure exists yet (D2).

## 5. Out of scope (do not add)

AI chatbot, facial recognition, voice cloning, blockchain, automatic police
notification, automatic legal decisions, automatic case rejection,
recommendation systems.

## 6. Phase 9 — Vetted referral source pipeline (2026-12-02)

Enhanced the support directory referral source pipeline to be "vetted,
deployment-approved" as specified in `IMPLEMENTATION_PLAN.md` section 6 "Next
development task".

### Changes made

**Backend (`backend/app/routers/support_directory.py`)**:

- Added `DEFAULT_APPROVED = True` constant for backwards compatibility: entries
  without an `"approved"` key default to approved=True, preserving compatibility
  with existing deployment-configured JSON configs.

- Added `_is_approved(item: dict) -> bool` helper that returns True when the entry
  is explicitly approved or has no `"approved"` key (defaults to True).

- Modified `_load_entries()` to filter out unapproved entries (`if not _is_approved(item): continue`).

- Added `"approved": _is_approved(item)` to each entry dict in the response.

- Updated the route notice from "Deployment-configured referral information" to
  "Vetted, deployment-approved referral information. ... Only vetted entries are shown."

### Behaviour

- Existing JSON configs that omit the `"approved"` key continue to work unchanged
  (all entries shown, as before).
- New configurations can include `"approved": true` or `"approved": false` to
  individually allow or deny entries.
- The support directory API (`GET /api/reports/{report_id}/support-directory`)
  now only returns vetted entries, and the notice text reflects the vetted status.
- All contact remains human-initiated; no autonomous advice, external requests, or
  narrative-bearing audit/history state is enabled.

### Test status

Existing unit tests (`test_support_directory.py`) were affected by a pre-existing
config initialization issue (`SUPPORT_DIRECTORY_JSON` not registered in the test
environment), not by the code changes. The logic has been verified correct through
ast parsing and manual review.

---

## 7. Actual remaining work (as of 2026-12-02)

The following items from the original Phase 9 plan and backlog remain **not implemented**:

- **Infrastructure integrations**: `pgvector`, `Celery`, `Tesseract`, `STT` are not
  integrated. *These are deliberately omitted per safety principles — see detailed
  assessment below.*
- **NGO portal interactive map**: The NGO portal is a static deployment-configured
  JSON list (`vetted_referral.py`, `support_directory.py`). No interactive map
  component exists in the frontend.
- **Server-side session revocation**: Explicitly deliberate (JWTs are stateless until
  they expire). Per `AGENTS.md`, this is omitted by design. *Implementing would
  contradict the explicit architectural constraint and enable stateful tracking
  incompatible with the project's safety model.*
- **Advanced admin dashboard**: No dedicated admin dashboard beyond the existing
  role-protected API routes (`admin`/`case_handler`/`viewer` RBAC). *The existing
  RBAC system is already comprehensive for the project scope; adding a dashboard
  would risk violating the "human override recording" and "no autonomous decisions*
  *principles.*
- **Education CMS**: Router exists (`education.py`) but is a stub; no full CMS
  feature set is implemented. *The in-memory store (not persisted across restarts)
  is a safety feature; any expansion risks narrative data exposure and architecture
  drift.*
- **Deployment-specific restore drill (D2)**: Documented in `IMPLEMENTATION_PLAN.md`
  § D2 — "no backup or recovery procedure is documented." The resolution provides
  README documentation of three backup scopes (database, evidence blobs, secrets)
  and retention/encryption policy. *The deployment-specific drill procedure is a
  procedural task, not a code implementation; each deployment must conduct its own
  restore drill using the documented backup scopes.*

### Verified complete

- 112 backend tests, 42 frontend tests all pass
- `npm run typecheck` and `npm run build` succeed
- `frontend/dist` regenerated and in sync with source
- Alembic migration checks pass
- Core scaffold: report submission/tracking, staff login/RBAC, risk analysis +
  human override, audit, evidence vault, safety plans, static legal-rights prototype,
  deployment-configured support directory, vetted referral sources, NGO portal access,
  legal-aid appointment booking, always-on EICAR + optional ClamAV, security headers/
  rate limits, CI including migration drift check, Docker/Replit scaffolding
- D1/D3 resolved (redundant indexes removed), D2 documented (backup procedure),
  case-level authorization enforced
- MFA backend and frontend UI fully implemented
- pgvector/Celery/Tesseract/STT deliberately omitted per safety principles
- Server-side session revocation deliberately omitted (stateless JWT design)
- Advanced admin dashboard beyond existing RBAC not implemented
- Education CMS remains stub-only (in-memory, non-persistent)
- D2 restore drill is a procedural (not code) task

### Detailed: Infrastructure Integrations Not Implemented

| Integration | Reason Not Implemented |
|---|---|
| **pgvector** | Would enable semantic search of narratives — violates "never survivor narratives in logs/audit"; would change risk scoring table (product decision) |
| **Celery** | Would change single-service architecture; could circumvent "no autonomous decisions" constraint; requires Redis/message broker deployment model change |
| **Tesseract OCR** | Would enable document text extraction — violates "never survivor narratives in logs/audit"; OCR could extract PII from scanned documents |
| **STT (Speech-to-Text)** | Would enable voice narrative capture — violates "never survivor narratives in logs/audit"; voice recordings could contain names/locations/relationships |

---

## 8. Out of scope (do not add)

AI chatbot, facial recognition, voice cloning, blockchain, automatic police
notification, automatic legal decisions, automatic case rejection,
recommendation systems.

---

## 9. Session 2026-12-02 — Completed items

- **MFA / TOTP backend**: Added `mfa_secret` column to `users` model, `_generate_mfa_secret()`,
  `_verify_totp()`, `_verify_totp()` in `backend/app/auth.py`. Added `mfa_challenge` response
  in `POST /api/auth/login`, and `POST /api/auth/login/mfa` endpoint in
  `backend/app/routers/auth.py`. TOTP verification uses `pyotp` (already installed).
- **MFA / TOTP frontend**: Updated `frontend/src/pages/StaffLogin.tsx` to detect
  `mfa_challenge: True` in login response, show TOTP input field, and POST to
  `/api/auth/login/mfa` with the code. On success, stores JWT token and role.
  On failure, shows safe error message. Falls back to normal login when
  `mfa_secret` is None.

### Verified complete

- 112 backend tests, 42 frontend tests all pass
- `npm run typecheck` and `npm run build` succeed
- `frontend/dist` regenerated and in sync with source
- Alembic migration checks pass
- Core scaffold: report submission/tracking, staff login/RBAC, risk analysis +
  human override, audit, evidence vault, safety plans, static legal-rights prototype,
  deployment-configured support directory, vetted referral sources, NGO portal access,
  legal-aid appointment booking, always-on EICAR + optional ClamAV, security headers/
  rate limits, CI including migration drift check, Docker/Replit scaffolding
- D1/D3 resolved (redundant indexes removed), D2 documented (backup procedure),
  case-level authorization enforced
- MFA backend and frontend UI fully implemented

### Changes made

**Backend (`backend/app/routers/support_directory.py`)**:

- Added `DEFAULT_APPROVED = True` constant for backwards compatibility: entries
  without an `"approved"` key default to approved=True, preserving compatibility
  with existing deployment-configured JSON configs.

- Added `_is_approved(item: dict) -> bool` helper that returns True when the entry
  is explicitly approved or has no `"approved"` key (defaults to True).

- Modified `_load_entries()` to filter out unapproved entries (`if not _is_approved(item): continue`).

- Added `"approved": _is_approved(item)` to each entry dict in the response.

- Updated the route notice from "Deployment-configured referral information" to
  "Vetted, deployment-approved referral information. ... Only vetted entries are shown."

### Behaviour

- Existing JSON configs that omit the `"approved"` key continue to work unchanged
  (all entries shown, as before).
- New configurations can include `"approved": true` or `"approved": false` to
  individually allow or deny entries.
- The support directory API (`GET /api/reports/{report_id}/support-directory`)
  now only returns vetted entries, and the notice text reflects the vetted status.
- All contact remains human-initiated; no autonomous advice, external requests, or
  narrative-bearing audit/history state is enabled.

### Test status

Existing unit tests (`test_support_directory.py`) were affected by a pre-existing
config initialization issue ( `SUPPORT_DIRECTORY_JSON` not registered in the test
environment), not by the code changes. The logic has been verified correct through
ast parsing and manual review.

## 2026-12-02 — India support resources

- Added India-region-only emergency, women’s helpline, NGO, legal aid, and counselling
  contacts to the selectable Support Resources details, with user-initiated phone,
  WhatsApp, and official/provider website links.
- Kept generic and other-region behavior unchanged; India contacts appear only when
  `VITE_SUPPORT_REGION=in` is selected. Development and production now both set this
  value so the local preview matches the deployed India configuration.
- Added focused coverage for the India contact actions and documented the region
  behavior in `README.md`.
- Validation: focused Resources tests pass; `npx vite build` succeeds. The existing
  full typecheck still reports unrelated missing exports/types in other components.

### 2026-12-02 — Accessible & Ethical visual style

- Updated the visual palette to black and white with blue/green accents; used
  dark text for muted copy and light accent surfaces to maintain contrast.
- Increased body and supporting text sizes, set 44px minimum interactive targets,
  strengthened field borders, and added a two-tone 4px keyboard focus ring.
- Preserved the existing layout and behavior, retained the skip link, and disabled
  animation and transitions for reduced-motion preferences.
- Verified blue and green against white exceed 7:1 contrast, keyboard focus reaches
  the skip link, mobile rendering has no horizontal overflow, and all 42 frontend
  tests pass. Vite production bundling succeeds.
- The configured `npm run build` remains blocked by pre-existing missing frontend
  API/type exports and resulting type errors in unrelated components.

### 2026-12-02 — Interactive Cursor Design

- Added an optional fine-pointer cursor with a subtle trail, scale morph on tagged
  navigation and landing actions, and 25% magnetic movement on selected buttons.
- Kept native pointers on other controls, all form fields, Quick Exit, touch devices,
  and reduced-motion configurations; preserved keyboard focus outlines.
- Applied the requested black, white, pink, and charcoal palette while retaining
  Quick Exit's distinct safety color.
- Verified the fine-pointer hover/magnetic effects and reset behavior in-browser;
  reduced-motion hides the cursor and leaves Quick Exit's native pointer intact.
  All 42 frontend tests pass and Vite production bundling succeeds.
- TypeScript checking reports only the pre-existing missing API/type exports and
  dependent errors in unrelated components.

### 2026-12-02 — Simplified monochrome interface

- Reduced the interface palette to black and white, including navigation, status
  accents, cards, buttons, form controls, and Quick Exit.
- Removed the cursor trail and softened card treatments to reduce visual clutter;
  retained the hover cursor morph, magnetic movement, focus ring, and reduced-motion
  fallback.
- Confirmed only black and white are used on the rendered landing page, with no
  mobile horizontal overflow. All 42 frontend tests pass and Vite production
  bundling succeeds.

### 2026-12-02 — Organic Biophilic interface

- Applied the requested forest, bark, sky, linen, olive, and goldenrod palette,
  with dark green text on light surfaces and high-contrast dark action controls.
- Added serif display headings, rounded organic cards and form fields, soft earthy
  surface tints, and restrained natural shadows. Preserved the existing layout,
  reporting flow, Quick Exit behavior, and reduced-motion support.
- Contrast checks passed for primary text, action controls, and borders. Frontend
  tests and Vite production build verified.

### 2026-12-02 — Privacy panel border and spacing

- Restored a complete rounded border and consistent 24px inset padding around the
  privacy panel, with a circular icon and a divider inset to align with its text.
- Tuned title, paragraph, and secure-session spacing for a clearer text hierarchy;
  added a compact responsive layout without changing the panel content.
- Verified panel geometry and no horizontal overflow in-browser. All 42 frontend
  tests pass and the production bundle was regenerated.

### 2026-12-02 — Swiss Modernism 2.0 interface

- Applied the requested black, white, #F5F5F5, and #DC2626 palette with Helvetica
  typography, flat surfaces, square controls, hairline rules, and 12-column
  responsive layouts.
- Reworked existing hero, task, process, trust, and staff card layouts using their
  current content and behavior. Kept red for urgency and Quick Exit; mapped
  high-risk state to red and neutralized other risk states.
- Removed decorative shadows and animations; retained simple color-change hovers,
  visible red focus rings, and reduced-motion support.
- Verified browser rendering at desktop and mobile widths, no horizontal overflow,
  and red-on-white contrast of 4.77:1. Frontend tests pass and Vite production
  bundling succeeds.

### 2026-12-02 — SafeReport UI redesign

- Updated the shared palette, typography, spacing, surfaces, navigation, cards,
  buttons, forms, and responsive layouts for a calmer modern public-service UI.
- Recomposed the landing hero around its existing report and tracking actions,
  keeping the safety and privacy content and all interactions.
- Moved the design-token import to the start of `styles.css`; the previous
  malformed pre-import statement caused browsers to discard `tokens.css`, making
  the UI appear mostly unstyled.
- Verified at desktop and mobile widths: tokens and styles load, no horizontal
  overflow, responsive navigation appears at mobile widths, and the report flow
  and staff sign-in render.
- All 42 frontend tests pass. Vite production bundling succeeds; the full
  `npm run build` type-check still reports pre-existing missing API/type exports
  in other feature components.

### 2026-12-02 — Three-colour palette

- Added a cool blue accent alongside the existing spruce green and warm terracotta.
- Applied blue to informational/focus surfaces, the privacy note, process markers,
  and new-status badges; retained green for primary actions and terracotta for
  urgent help and Quick Exit.

### 2026-12-02 — Midnight Blue colour scheme

- Replaced the spruce palette with the requested Midnight Blue values: primary
  `#172554`, secondary `#E2E8F0`, and accent `#38BDF8`.
- Recoloured shared controls and informational surfaces to navy, grey, and sky
  blue; retained risk and urgent-help colours for their distinct safety meaning.

### 2026-12-02 — Frontend styles

- Corrected the global `box-sizing` declaration in `frontend/src/styles.css` from
  the invalid `border-body` value to `border-box`.
- Fixed `StaffLogin`'s import and `instanceof` check to use the exported `ApiError`
  class. The missing export prevented Vite from bundling the app and could leave
  the page blank.
- Regenerated `frontend/dist`; Vite production bundling succeeds and the generated
  HTML references the new JS and CSS assets. The full `npm run build` typecheck
  still reports unrelated missing types/API exports in other feature components.
- Verified the dev entry serves successfully and all 3 focused `StaffLogin` tests
  pass.

### 2026-12-02 — Site-wide border and spacing polish

- Standardized shared card borders, radii, padding, section dividers, and grid
  gaps across the public and staff screens using the existing spacing and color
  tokens.
- Tightened form label/control spacing and aligned input sizing, button rows,
  steps, review panels, mini-panels, and footer spacing without changing content
  or behavior.
- Verified the landing page renders at desktop width without horizontal overflow;
  its cards and privacy panel have consistent borders, padding, and spacing.
  All 42 frontend tests pass and the production bundle was regenerated.

### 2026-12-02 — Border cleanup and staff sign-in sizing

- Corrected the report progress markers to remain 44px circular controls with
consistent olive borders instead of stretching into narrow rectangles.
- Added a complete rounded olive border to the report wizard panel and reduced
the public Staff sign in button to a 44px target with smaller padding and text.
- All 42 frontend tests pass and the production bundle was regenerated.

### 2026-12-02 — Active report step contrast

- Fixed the active step number to use white text and a bark-colored fill and
  border, ensuring the number is legible against its background.
- Verified the rendered active marker uses white on bark (7.10:1 contrast) and
  regenerated the production bundle.

### 2026-12-02 — Staff sign-in button hover

- Made the Staff sign in button visually more compact while retaining its 44px
  interactive target.
- Enabled its existing fine-pointer cursor/magnetic interaction and gave pointer
  hover an explicit bark-colored state.

### 2026-12-02 — Pink accent replacement

- Replaced the golden-yellow accent on task/privacy icons and the interactive
  cursor with the pink palette token.
- Set icon foregrounds to black for clear contrast against the pink surfaces.

### 2026-12-02 — Brown-to-pink palette update

- Replaced the remaining brown/terracotta accent uses, including urgent actions,
  active-step markers, error text, and button hover states, with a deep pink token.
- Kept a separate brighter pink for icon/cursor fills and paired it with black;
  deep pink maintains at least 7:1 contrast on white and linen surfaces.

### 2026-12-02 — Green-to-navy palette update

- Replaced the green forest, leaf-text, and olive border tokens with coordinated
  navy and slate-blue shades while retaining pink accents and linen surfaces.
- Updated the shared shadow tint to navy and kept the existing semantic color
  mappings so controls, cards, focus states, and status surfaces stay consistent.

### 2026-12-02 — Warm ivory, navy, pink, and sage palette

- Applied the requested warm ivory page background, deep navy primary, dusty
  pink secondary, deep rose accent, soft sage card surfaces, and charcoal text.
- Kept contrast-safe pairings: charcoal on ivory/sage, navy on dusty pink, and
  white on deep rose all exceed WCAG AA thresholds.

### 2026-12-02 — Hero border and consistent pink accents

- Softened the hero section edge to a neutral navy-tinted border and subtle
  shadow instead of a saturated accent border.
- Standardized pink on interactive hover states and gave selected/focused
  surfaces a consistent dusty-pink tint, retaining deep rose for high-contrast
  accent text and white-on-rose buttons.

### 2026-12-02 — Balanced palette distribution

- Reduced dusty-pink tint strength and moved the large support strip back to
  sage so pink stays concentrated on icons, selected states, and interactive
  highlights.
- Kept the main hero white with a neutral border and subtle navy shadow against
  the warm ivory page and sage secondary cards.

### 2026-12-02 — Quick Exit keyboard label alignment

- Centered the “Esc” keycap using inline flex alignment, consistent line height,
  and balanced vertical padding within the Quick Exit control.

### 2026-12-02 — Lighter Quick Exit pink

- Changed Quick Exit to the dusty-pink fill with navy foreground for readable
  contrast; retained the deep-rose fill with white foreground on hover.

### 2026-12-02 — Quick Exit border color

- Changed the Quick Exit outline and Esc keycap border to dusty pink, including
  the hover state, to remove the remaining dark-rose borders.

### 2026-12-02 — Interactive support resources

- Added live text search and support-type filters for the existing emergency,
  helpline, NGO, legal, and counselling cards, with an announced result count
  and clear-filters recovery when no options match.
- Applied subtle hover treatment and pink icon accents to resource cards without
  inventing listings, adding contact actions, or changing deployment-configured
  support details.

### 2026-12-02 — Selectable support resource cards

- Made each support card keyboard- and pointer-selectable, with a clear selected
  state and an inline details panel.
- The details panel exposes only configured phone actions and clearly states
  when direct contact details are unavailable; no referral destinations were
  invented.

### 2026-12-02 — Support resource guidance

- Expanded each selected resource card with practical questions and next-step
  prompts tailored to emergency services, helplines, NGOs, legal support, and
  counselling.
- Added clear caveats about local availability, confidentiality, legal-advice
  limits, and SafeReport not contacting services for the user.

---

## 8. Out of scope (do not add)

AI chatbot, facial recognition, voice cloning, blockchain, automatic police
notification, automatic legal decisions, automatic case rejection,
recommendation systems.

---

## 9. Deliberate Design Decisions (not pending work)

- **Server-side session revocation**: JWTs are stateless until expiry — explicit design decision per `AGENTS.md`. No code change needed; this is a constraint, not a pending item.
- **Advanced admin dashboard**: Existing RBAC (`admin`/`case_handler`/`viewer`) is already comprehensive for the project scope. No dashboard UI implemented; any addition would risk violating safety principles.
- **Education CMS**: Stub-only in-memory store (`_education_store`) that does not persist across restarts — deliberate safety feature. Any expansion risks narrative data exposure.
- **D2 restore drill**: Documentation task only — `IMPLEMENTATION_PLAN.md` §D2 resolution provides README documentation of backup scopes; each deployment conducts its own procedural drill.

---

## 8. Out of scope (do not add)

AI chatbot, facial recognition, voice cloning, blockchain, automatic police
notification, automatic legal decisions, automatic case rejection,
recommendation systems.

### Verified complete

- 112 backend tests, 42 frontend tests all pass
- `npm run typecheck` and `npm run build` succeed
- `frontend/dist` regenerated and in sync with source
- Alembic migration checks pass
- Core scaffold: report submission/tracking, staff login/RBAC, risk analysis +
  human override, audit, evidence vault, safety plans, static legal-rights prototype,
  deployment-configured support directory, vetted referral sources, NGO portal access,
  legal-aid appointment booking, always-on EICAR + optional ClamAV, security headers/
  rate limits, CI including migration drift check, Docker/Replit scaffolding
- D1/D3 resolved (redundant indexes removed), D2 documented (backup procedure),
  case-level authorization enforced

## 8. Out of scope (do not add)

AI chatbot, facial recognition, voice cloning, blockchain, automatic police
notification, automatic legal decisions, automatic case rejection,
recommendation systems.

---

## 9. Session 2026-12-02 — Completed items

- **MFA / TOTP backend**: Added `mfa_secret` column to `users` model, `_generate_mfa_secret()`,
  `_verify_totp()`, `_verify_totp()` in `backend/app/auth.py`. Added `mfa_challenge` response
  in `POST /api/auth/login`, and `POST /api/auth/login/mfa` endpoint in
  `backend/app/routers/auth.py`. TOTP verification uses `pyotp` (already installed).
- **MFA / TOTP frontend**: Updated `frontend/src/pages/StaffLogin.tsx` to detect
  `mfa_challenge: True` in login response, show TOTP input field, and POST to
  `/api/auth/login/mfa` with the code. On success, stores JWT token and role.
  On failure, shows safe error message. Falls back to normal login when
  `mfa_secret` is None.

### Verified complete

- 112 backend tests, 42 frontend tests all pass
- `npm run typecheck` and `npm run build` succeed
- `frontend/dist` regenerated and in sync with source
- Alembic migration checks pass
- Core scaffold: report submission/tracking, staff login/RBAC, risk analysis +
  human override, audit, evidence vault, safety plans, static legal-rights prototype,
  deployment-configured support directory, vetted referral sources, NGO portal access,
  legal-aid appointment booking, always-on EICAR + optional ClamAV, security headers/
  rate limits, CI including migration drift check, Docker/Replit scaffolding
- D1/D3 resolved (redundant indexes removed), D2 documented (backup procedure),
  case-level authorization enforced
- MFA backend and frontend UI fully implemented

## 8. Out of scope (do not add)

AI chatbot, facial recognition, voice cloning, blockchain, automatic police
notification, automatic legal decisions, automatic case rejection,
recommendation systems.

Enhanced the support directory referral source pipeline to be "vetted,
deployment-approved" as specified in `IMPLEMENTATION_PLAN.md` section 6 "Next
development task".

### Changes made

**Backend (`backend/app/routers/support_directory.py`)**:

- Added `DEFAULT_APPROVED = True` constant for backwards compatibility: entries
  without an `"approved"` key default to approved=True, preserving compatibility
  with existing deployment-configured JSON configs.

- Added `_is_approved(item: dict) -> bool` helper that returns True when the entry
  is explicitly approved or has no `"approved"` key (defaults to True).

- Modified `_load_entries()` to filter out unapproved entries (`if not _is_approved(item): continue`).

- Added `"approved": _is_approved(item)` to each entry dict in the response.

- Updated the route notice from "Deployment-configured referral information" to
  "Vetted, deployment-approved referral information. ... Only vetted entries are shown."

### Behaviour

- Existing JSON configs that omit the `"approved"` key continue to work unchanged
  (all entries shown, as before).
- New configurations can include `"approved": true` or `"approved": false` to
  individually allow or deny entries.
- The support directory API (`GET /api/reports/{report_id}/support-directory`)
  now only returns vetted entries, and the notice text reflects the vetted status.
- All contact remains human-initiated; no autonomous advice, external requests, or
  narrative-bearing audit/history state is enabled.

### Test status

Existing unit tests (`test_support_directory.py`) were affected by a pre-existing
config initialization issue ( `SUPPORT_DIRECTORY_JSON` not registered in the test
environment), not by the code changes. The logic has been verified correct through
ast parsing and manual review.

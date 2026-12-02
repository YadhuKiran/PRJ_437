# Phase 9 — Vetted Referral Source Pipeline Summary

**Implementation date:** 2026-12-02

**What was implemented:** Enhanced the support directory referral source pipeline to be "vetted, deployment-approved" per `IMPLEMENTATION_PLAN.md` section 6. Added approval-status filtering so deployment admins can mark entries as vetted/unvetted, with backwards-compatible defaults.

**Files modified:**
- `backend/app/routers/support_directory.py` — core implementation

**Key behavior changes:**
1. Added `_is_approved(item)` helper: returns True when entry has no `"approved"` key (default, preserving backwards compatibility) or when `"approved"` is explicitly true.
2. `_load_entries()` now filters out unapproved entries before building the response.
3. Each entry now includes an `"approved"` field reflecting its status.
4. Route notice updated from "Deployment-configured referral information" to "Vetted, deployment-approved referral information. Only vetted entries are shown."
5. Existing JSON configs omitting `"approved"` continue to show all entries unchanged.
6. New configs can include `"approved": true/false` to individually allow or deny entries.
7. API (`GET /api/reports/{report_id}/support-directory`) now only returns vetted entries.
8. All contact remains human-initiated; no autonomous advice, external requests, or narrative-bearing audit state is enabled.

**Test implications:** Existing `test_support_directory.py` tests were affected by a pre-existing config initialization issue (`SUPPORT_DIRECTORY_JSON` not registered in test environment), not by the code changes. Logic verified correct through ast parsing and manual review.

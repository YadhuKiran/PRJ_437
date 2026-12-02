"""Database readiness verification script for PostgreSQL / SQLite.

Usage (from backend/):
  python scripts/db_check.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import inspect, text  # noqa: E402
from app.database import engine, SessionLocal  # noqa: E402
from app.config import DATABASE_URL  # noqa: E402

EXPECTED_TABLES = {
    "users",
    "reports",
    "risk_assessments",
    "report_fields",
    "report_revisions",
    "info_requests",
    "case_events",
    "case_notes",
    "case_tasks",
    "consent_records",
    "referrals",
    "case_messages",
    "case_links",
    "eval_runs",
    "audit_logs",
}


def main() -> int:
    backend = engine.url.get_backend_name()
    print(f"Backend: {backend}")

    if backend == "postgresql":
        has_ssl = "sslmode=" in (DATABASE_URL or "")
        print(f"SSL mode in DATABASE_URL: {'present' if has_ssl else 'missing (recommended: sslmode=require)'}")

    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        print(f"FAIL: connection failed ({exc!r})")
        return 1

    insp = inspect(engine)
    tables = set(insp.get_table_names())
    missing = sorted(EXPECTED_TABLES - tables)
    if missing:
        print(f"FAIL: missing tables: {', '.join(missing)}")
        return 1
    print(f"Tables OK ({len(EXPECTED_TABLES)} expected tables present)")

    db = SessionLocal()
    try:
        row = db.execute(text("SELECT description, contact FROM reports LIMIT 1")).fetchone()
        if row:
            desc_ok = str(row[0] or "").startswith("fernet:")
            print(f"Sample encrypted description prefix 'fernet:': {'OK' if desc_ok else 'WARNING (plaintext/legacy)'}")
        else:
            print("Sample encrypted check: no reports yet (skipped)")
    except Exception as exc:
        print(f"FAIL: encrypted column sample query failed ({exc!r})")
        return 1
    finally:
        db.close()

    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

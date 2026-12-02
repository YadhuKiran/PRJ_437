"""Initialize and verify database schema for PostgreSQL (Neon/Supabase) or SQLite.

Usage (from backend/):
  python scripts/setup_db.py
"""
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import inspect, text  # noqa: E402
import app.models  # noqa: F401, E402
from app.config import DATABASE_URL  # noqa: E402
from app.database import (  # noqa: E402
    Base,
    engine,
    ensure_case_message_columns,
    ensure_report_columns,
    ensure_risk_assessment_columns,
    ensure_user_columns,
)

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
    url = DATABASE_URL or ""
    if url.startswith("postgres"):
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        is_local = host in ("localhost", "127.0.0.1", "::1", "")
        if not is_local and "sslmode=require" not in url:
            print("FAIL: Non-localhost PostgreSQL DATABASE_URL must include sslmode=require")
            return 1

    try:
        Base.metadata.create_all(bind=engine)
        ensure_user_columns()
        ensure_report_columns()
        ensure_risk_assessment_columns()
        ensure_case_message_columns()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        print(f"FAIL: database setup error ({exc!r})")
        return 1

    insp = inspect(engine)
    tables = set(insp.get_table_names())
    missing = sorted(EXPECTED_TABLES - tables)
    if missing:
        print(f"FAIL: missing tables: {', '.join(missing)}")
        return 1

    print(f"PASS ({engine.url.get_backend_name()}, {len(EXPECTED_TABLES)} tables verified)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

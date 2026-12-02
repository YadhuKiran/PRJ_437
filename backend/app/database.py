"""SQLAlchemy engine/session. Works with PostgreSQL or SQLite fallback.

Crash-loop safe: engine creation never raises at import time. If DATABASE_URL
is unset/invalid (e.g. Replit injects an unreachable Postgres URL), fall back
to a local SQLite file so `import app.main` + uvicorn boot still succeed.
"""
import logging
import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base

from .config import DATABASE_URL, is_production

logger = logging.getLogger("safereport.database")
SQLITE_FALLBACK_URL = "sqlite:///./dv_reports.db"


def _make_engine(url: str):
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    # Short timeouts so an unreachable Postgres fails fast instead of
    # hanging the boot until Replit's health check times out.
    if url.startswith("sqlite"):
        eng = create_engine(url, connect_args=connect_args)

        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return eng
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=240,
        pool_size=5,
        max_overflow=10,
        connect_args={"connect_timeout": 20},
    )


def build_engine(url: str):
    """Create SQLAlchemy engine, logging a warning if SQLite fallback triggers."""
    try:
        eng = _make_engine(url)
        _ = eng.url
        if is_production() and eng.url.get_backend_name() == "sqlite":
            logger.warning(
                "Running with SQLite in production; data may not persist across redeploys. "
                "Set DATABASE_URL to PostgreSQL."
            )
        return eng
    except Exception as e:  # e.g. bad scheme, missing driver
        logger.warning("DATABASE_URL unusable (%s); falling back to local SQLite", type(e).__name__)
        os.environ["DATABASE_URL"] = SQLITE_FALLBACK_URL
        return _make_engine(SQLITE_FALLBACK_URL)


engine = build_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_report_columns() -> None:
    """Idempotently add new Report columns to existing DBs (SQLite/Postgres)."""
    from sqlalchemy import inspect, text

    cols = {
        "safe_to_call": "BOOLEAN NOT NULL DEFAULT 0",
        "safe_to_text": "BOOLEAN NOT NULL DEFAULT 0",
        "safe_to_email": "BOOLEAN NOT NULL DEFAULT 0",
        "best_time": "VARCHAR(100)",
        "tracking_passphrase_hash": "VARCHAR(128)",
        "tracking_salt": "VARCHAR(64)",
        "assigned_to": "INTEGER",
        "assigned_at": "DATETIME",
        "first_response_at": "DATETIME",
        "sla_due_at": "DATETIME",
        "closed_reason": "VARCHAR(40)",
        "closed_at": "DATETIME",
        "follow_up_at": "DATETIME",
        "reporter_updated": "BOOLEAN NOT NULL DEFAULT 0",
        "loc_city": "VARCHAR(100)",
        "loc_lat_coarse": "FLOAT",
        "loc_lon_coarse": "FLOAT",
        "loc_kind": "VARCHAR(30)",
        "loc_precise": "TEXT",
        "message_attention": "BOOLEAN NOT NULL DEFAULT 0",
    }
    try:
        insp = inspect(engine)
        if not insp.has_table("reports"):
            return
        existing = {c["name"] for c in insp.get_columns("reports")}
        with engine.begin() as conn:
            for name, ddl in cols.items():
                if name not in existing:
                    if engine.url.get_backend_name() == "postgresql":
                        pg_ddl = (
                            ddl.replace("DEFAULT 0", "DEFAULT FALSE")
                            .replace("DATETIME", "TIMESTAMP")
                            .replace("FLOAT", "DOUBLE PRECISION")
                        )
                        conn.execute(text(f"ALTER TABLE reports ADD COLUMN IF NOT EXISTS {name} {pg_ddl}"))
                    else:
                        conn.execute(text(f"ALTER TABLE reports ADD COLUMN {name} {ddl}"))
    except Exception as e:
        logger.warning("Could not ensure report columns (%r)", e)


def ensure_risk_assessment_columns() -> None:
    """Idempotently add new RiskAssessment columns to existing DBs."""
    from sqlalchemy import inspect, text

    cols = {
        "jev_answers": "JSON",
        "jev_model": "VARCHAR(80)",
        "jev_source": "VARCHAR(20)",
        "jev_latency_ms": "INTEGER",
        "needs_review": "BOOLEAN NOT NULL DEFAULT 1",
        "review_reasons": "JSON",
        "attention_flag": "BOOLEAN NOT NULL DEFAULT 0",
        "stale": "BOOLEAN NOT NULL DEFAULT 0",
        "input_sha256": "VARCHAR(64)",
        "redaction_counts": "JSON",
        "rules_version": "VARCHAR(30)",
        "thresholds": "JSON",
        "trace": "JSON",
    }
    try:
        insp = inspect(engine)
        if not insp.has_table("risk_assessments"):
            return
        existing = {c["name"] for c in insp.get_columns("risk_assessments")}
        with engine.begin() as conn:
            for name, ddl in cols.items():
                if name not in existing:
                    if engine.url.get_backend_name() == "postgresql":
                        pg_ddl = (
                            ddl.replace("DEFAULT 1", "DEFAULT TRUE")
                            .replace("DEFAULT 0", "DEFAULT FALSE")
                            .replace("JSON", "JSONB")
                        )
                        conn.execute(text(f"ALTER TABLE risk_assessments ADD COLUMN IF NOT EXISTS {name} {pg_ddl}"))
                    else:
                        conn.execute(text(f"ALTER TABLE risk_assessments ADD COLUMN {name} {ddl}"))
    except Exception as e:
        logger.warning("Could not ensure risk_assessment columns (%r)", e)


def ensure_user_columns() -> None:
    """Idempotently add User availability/assignment columns to existing DBs."""
    from sqlalchemy import inspect, text

    cols = {
        "is_active": "BOOLEAN NOT NULL DEFAULT 1",
        "is_available": "BOOLEAN NOT NULL DEFAULT 1",
        "last_assigned_at": "DATETIME",
    }
    try:
        insp = inspect(engine)
        if not insp.has_table("users"):
            return
        existing = {c["name"] for c in insp.get_columns("users")}
        with engine.begin() as conn:
            for name, ddl in cols.items():
                if name not in existing:
                    if engine.url.get_backend_name() == "postgresql":
                        pg_ddl = ddl.replace("DEFAULT 1", "DEFAULT TRUE").replace("DATETIME", "TIMESTAMP")
                        conn.execute(text(f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {name} {pg_ddl}"))
                    else:
                        conn.execute(text(f"ALTER TABLE users ADD COLUMN {name} {ddl}"))
    except Exception as e:
        logger.warning("Could not ensure user columns (%r)", e)


def ensure_case_message_columns() -> None:
    """Idempotently add triage/type columns to case_messages."""
    from sqlalchemy import inspect, text

    cols = {
        "message_type": "VARCHAR(30) NOT NULL DEFAULT 'text'",
        "triage_urgency": "VARCHAR(30)",
        "triage_source": "VARCHAR(20)",
        "triage_confidence": "FLOAT",
        "triage_flags": "JSON",
    }
    try:
        insp = inspect(engine)
        if not insp.has_table("case_messages"):
            return
        existing = {c["name"] for c in insp.get_columns("case_messages")}
        with engine.begin() as conn:
            for name, ddl in cols.items():
                if name not in existing:
                    if engine.url.get_backend_name() == "postgresql":
                        pg_ddl = ddl.replace("FLOAT", "DOUBLE PRECISION").replace("JSON", "JSONB")
                        conn.execute(text(f"ALTER TABLE case_messages ADD COLUMN IF NOT EXISTS {name} {pg_ddl}"))
                    else:
                        conn.execute(text(f"ALTER TABLE case_messages ADD COLUMN {name} {ddl}"))
    except Exception as e:
        logger.warning("Could not ensure case_message columns (%r)", e)

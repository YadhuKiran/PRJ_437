"""Existing domain models + ONE new table: risk_assessments."""
import datetime
from sqlalchemy import Column, Integer, Float, String, Text, DateTime, ForeignKey, Boolean, JSON, UniqueConstraint, text

from .database import Base
from .crypto import EncryptedText


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(80), unique=True, nullable=False)
    password_hash = Column(String(256), nullable=False)
    salt = Column(String(64), nullable=False)
    # Roles: admin | case_handler | viewer
    role = Column(String(20), nullable=False, default="viewer")
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    is_available = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    last_assigned_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class Report(Base):
    __tablename__ = "reports"
    id = Column(Integer, primary_key=True)
    case_id = Column(String(20), unique=True, nullable=False)  # e.g. SR-48291
    reporter_type = Column(String(20), nullable=False, default="victim")  # victim|anonymous|third_party
    contact = Column(EncryptedText(), nullable=True)  # optional, empty for anonymous; encrypted at rest
    safe_to_call = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    safe_to_text = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    safe_to_email = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    best_time = Column(String(100), nullable=True)
    location = Column(String(255), nullable=True)
    loc_city = Column(String(100), nullable=True)
    loc_lat_coarse = Column(Float, nullable=True)
    loc_lon_coarse = Column(Float, nullable=True)
    loc_kind = Column(String(30), nullable=True)  # incident | reporter_current
    loc_precise = Column(EncryptedText(), nullable=True)
    incident_date = Column(String(50), nullable=True)
    description = Column(EncryptedText(), nullable=False)  # victim narrative - encrypted at rest, NEVER log
    tracking_passphrase_hash = Column(String(128), nullable=True)
    tracking_salt = Column(String(64), nullable=True)
    status = Column(String(20), nullable=False, default="new")  # new|under_review|closed
    assigned_to = Column(Integer, ForeignKey("users.id"), nullable=True)
    assigned_at = Column(DateTime, nullable=True)
    first_response_at = Column(DateTime, nullable=True)
    sla_due_at = Column(DateTime, nullable=True)
    closed_reason = Column(String(40), nullable=True)
    closed_at = Column(DateTime, nullable=True)
    follow_up_at = Column(DateTime, nullable=True)
    reporter_updated = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    message_attention = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class RiskAssessment(Base):
    """New AI table. JSON/JSONB where appropriate (JSON works on both PG and SQLite)."""
    __tablename__ = "risk_assessments"
    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), unique=True, nullable=False)
    risk_score = Column(Integer, nullable=True)
    risk_level = Column(String(10), nullable=True)  # LOW|MEDIUM|HIGH|UNAVAILABLE
    abuse_types = Column(JSON, nullable=True)
    threat_indicators = Column(JSON, nullable=True)
    ai_summary = Column(Text, nullable=True)
    ai_available = Column(Boolean, default=True)
    ai_generated_at = Column(DateTime, default=datetime.datetime.utcnow)
    # Deeper Jev decision-support metadata (additive; never alters risk_score/risk_level)
    jev_answers = Column(JSON, nullable=True)
    jev_model = Column(String(80), nullable=True)
    jev_source = Column(String(20), nullable=True)  # live | offline | unavailable
    jev_latency_ms = Column(Integer, nullable=True)
    needs_review = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    review_reasons = Column(JSON, nullable=True)
    attention_flag = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    stale = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    input_sha256 = Column(String(64), nullable=True)
    redaction_counts = Column(JSON, nullable=True)
    rules_version = Column(String(30), nullable=True)
    thresholds = Column(JSON, nullable=True)
    trace = Column(JSON, nullable=True)
    # Human override (decision support only - AI never decides finally)
    human_override = Column(String(10), nullable=True)
    override_reason = Column(Text, nullable=True)
    override_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    override_at = Column(DateTime, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    actor_id = Column(Integer, nullable=True)
    actor_role = Column(String(20), nullable=True)
    action = Column(String(80), nullable=False)
    report_id = Column(Integer, nullable=True)
    # Details must NEVER contain the victim narrative.
    details = Column(JSON, nullable=True)
    timestamp = Column(DateTime, default=datetime.datetime.utcnow)


class CaseEvent(Base):
    __tablename__ = "case_events"
    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    event_type = Column(String(40), nullable=False)
    meta = Column(JSON, nullable=True)  # metadata only - NEVER narrative or note text
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class CaseNote(Base):
    __tablename__ = "case_notes"
    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    author_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    body = Column(EncryptedText(), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class Referral(Base):
    __tablename__ = "referrals"
    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    type = Column(String(30), nullable=False)  # shelter|legal|medical|counselling|police|other
    organization = Column(String(255), nullable=False)
    status = Column(String(30), nullable=False, default="planned")  # planned|contacted|accepted|declined|completed
    notes = Column(EncryptedText(), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)


class CaseMessage(Base):
    __tablename__ = "case_messages"
    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    sender = Column(String(20), nullable=False)  # staff|reporter
    message_type = Column(String(30), nullable=False, default="text", server_default=text("'text'"))
    body = Column(EncryptedText(), nullable=False)
    triage_urgency = Column(String(30), nullable=True)
    triage_source = Column(String(20), nullable=True)
    triage_confidence = Column(Float, nullable=True)
    triage_flags = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    read_at = Column(DateTime, nullable=True)


class CaseLink(Base):
    __tablename__ = "case_links"
    __table_args__ = (UniqueConstraint("report_a", "report_b", name="uq_case_links_pair"),)
    id = Column(Integer, primary_key=True)
    report_a = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    report_b = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    source = Column(String(20), nullable=False, default="offline")
    probability = Column(Float, nullable=False, default=0.0)
    status = Column(String(20), nullable=False, default="suggested")  # suggested|confirmed|dismissed
    decided_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    decided_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class EvalRun(Base):
    __tablename__ = "eval_runs"
    id = Column(Integer, primary_key=True)
    provider = Column(String(20), nullable=False)  # offline | live
    ran_at = Column(DateTime, default=datetime.datetime.utcnow)
    n = Column(Integer, nullable=False, default=0)
    metrics = Column(JSON, nullable=False)
    ran_by = Column(Integer, ForeignKey("users.id"), nullable=True)


class CaseTask(Base):
    __tablename__ = "case_tasks"
    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(255), nullable=False)
    status = Column(String(20), nullable=False, default="todo")  # todo|done|skipped
    due_at = Column(DateTime, nullable=True)
    completed_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class ConsentRecord(Base):
    __tablename__ = "consent_records"
    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    scope = Column(String(30), nullable=False)  # police|shelter|legal|medical|other
    status = Column(String(20), nullable=False)  # granted|declined|not_asked
    recorded_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    recorded_at = Column(DateTime, default=datetime.datetime.utcnow)
    note = Column(EncryptedText(), nullable=True)


class InfoRequest(Base):
    __tablename__ = "info_requests"
    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    requested_fields = Column(JSON, nullable=False)
    message = Column(EncryptedText(), nullable=True)
    status = Column(String(20), nullable=False, default="open")  # open|answered|cancelled
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    answered_at = Column(DateTime, nullable=True)


class ReportField(Base):
    __tablename__ = "report_fields"
    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    field = Column(String(40), nullable=False)
    value = Column(EncryptedText(), nullable=False)
    confidence = Column(Float, nullable=False, default=0.0)
    source = Column(String(20), nullable=False, default="local_rules")  # local_rules|jev|reporter|staff
    status = Column(String(20), nullable=False, default="proposed")  # proposed|confirmed|edited|rejected
    char_start = Column(Integer, nullable=True)
    char_end = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)


class ReportRevision(Base):
    __tablename__ = "report_revisions"
    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    source = Column(String(20), nullable=False)  # reporter|staff
    changed_fields = Column(JSON, nullable=False)  # field names only
    old_values = Column(EncryptedText(), nullable=False)  # JSON encrypted
    new_values = Column(EncryptedText(), nullable=False)  # JSON encrypted
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

"""Case ownership, SLA calculation, overdue detection, and timeline event helpers."""
import datetime
from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import config
from .audit import audit
from .models import CaseEvent, Report, RiskAssessment, User

CLOSED_REASONS = (
    "resolved_support_provided",
    "referred_out",
    "reporter_withdrew",
    "unable_to_contact",
    "duplicate",
    "other",
)
REFERRAL_TYPES = ("shelter", "legal", "medical", "counselling", "police", "other")
REFERRAL_STATUSES = ("planned", "contacted", "accepted", "declined", "completed")


def record_event(
    db: Session,
    report_id: int,
    event_type: str,
    actor_id: int | None = None,
    meta: dict | None = None,
) -> CaseEvent:
    ev = CaseEvent(
        report_id=report_id,
        actor_id=actor_id,
        event_type=event_type,
        meta=meta or {},
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return ev


def sla_hours_for_band(band: str | None) -> int:
    b = (band or "").upper()
    if b == "HIGH":
        return config.SLA_HIGH_HOURS
    if b == "LOW":
        return config.SLA_LOW_HOURS
    return config.SLA_MEDIUM_HOURS


def final_band(assessment: RiskAssessment | None) -> str:
    if not assessment:
        return "MEDIUM"
    if assessment.human_override in ("LOW", "MEDIUM", "HIGH"):
        return assessment.human_override
    if assessment.risk_level in ("LOW", "MEDIUM", "HIGH"):
        return assessment.risk_level
    return "MEDIUM"


def compute_sla_due(created_at: datetime.datetime | None, band: str | None) -> datetime.datetime:
    base = created_at or datetime.datetime.utcnow()
    return base + datetime.timedelta(hours=sla_hours_for_band(band))


def is_report_overdue(
    sla_due_at: datetime.datetime | None,
    first_response_at: datetime.datetime | None,
    status: str | None,
    now: datetime.datetime | None = None,
) -> bool:
    if sla_due_at is None or first_response_at is not None or status == "closed":
        return False
    cur = now or datetime.datetime.utcnow()
    return cur > sla_due_at


def check_and_record_overdue(db: Session, report: Report) -> bool:
    overdue = is_report_overdue(report.sla_due_at, report.first_response_at, report.status)
    if not overdue:
        return False
    existing = (
        db.query(CaseEvent)
        .filter(CaseEvent.report_id == report.id, CaseEvent.event_type == "sla_breached")
        .first()
    )
    if not existing:
        record_event(
            db,
            report.id,
            "sla_breached",
            actor_id=None,
            meta={"sla_due_at": report.sla_due_at.isoformat() if report.sla_due_at else None},
        )
        audit(
            db,
            "sla_breached",
            report_id=report.id,
            details={"case_id": report.case_id},
        )
    return True


def mark_first_response_if_owner(report: Report, staff: User) -> None:
    if report.first_response_at is None and report.assigned_to == staff.id:
        report.first_response_at = datetime.datetime.utcnow()


def require_case_owner_or_admin(report: Report, staff: User) -> None:
    if staff.role == "admin":
        return
    if staff.role == "case_handler" and report.assigned_to == staff.id:
        return
    raise HTTPException(status_code=403, detail="Case must be assigned to you")

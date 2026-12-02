"""Data retention helper: purge closed cases older than RETENTION_DAYS."""
import datetime
from sqlalchemy.orm import Session
from . import config
from .models import (
    CaseEvent, CaseLink, CaseMessage, CaseNote, CaseTask, ConsentRecord, InfoRequest,
    Referral, Report, ReportField, ReportRevision, RiskAssessment,
)
from .audit import audit


def purge_expired_closed_reports(db: Session, retention_days: int | None = None) -> int:
    """Delete closed reports (and child records) older than retention_days."""
    days = config.RETENTION_DAYS if retention_days is None else retention_days
    if days <= 0:
        return 0
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(days=days)
    expired = (
        db.query(Report)
        .filter(Report.status == "closed", Report.created_at < cutoff)
        .all()
    )
    if not expired:
        return 0
    ids = [r.id for r in expired]
    db.query(CaseLink).filter((CaseLink.report_a.in_(ids)) | (CaseLink.report_b.in_(ids))).delete(synchronize_session=False)
    for model in (ReportField, CaseTask, ConsentRecord, InfoRequest, ReportRevision, CaseNote, CaseMessage, Referral, CaseEvent, RiskAssessment):
        db.query(model).filter(model.report_id.in_(ids)).delete(synchronize_session=False)
    db.query(Report).filter(Report.id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    audit(db, "retention_purge", details={"deleted_count": len(ids), "retention_days": days})
    return len(ids)

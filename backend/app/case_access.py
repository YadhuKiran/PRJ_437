from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models import CaseAssignment, Report, User

STAFF_ROLES = ("admin", "case_handler", "viewer")
ASSIGNABLE_ROLES = ("case_handler", "viewer")


def get_case(db: Session, report_id: int) -> Report:
    report = db.query(Report).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


def can_access_case(user: User, report: Report, db: Session) -> bool:
    if user.role == "admin":
        return True
    if user.role not in STAFF_ROLES:
        return False
    return (
        db.query(CaseAssignment.id)
        .filter(
            CaseAssignment.report_id == report.id,
            CaseAssignment.user_id == user.id,
        )
        .first()
        is not None
    )


def require_case_access(user: User, report: Report, db: Session) -> None:
    if not can_access_case(user, report, db):
        raise HTTPException(status_code=403, detail="Forbidden: not assigned to this case")


def assigned_report_ids(user: User, db: Session) -> set[int] | None:
    if user.role == "admin":
        return None
    return {
        row[0]
        for row in db.query(CaseAssignment.report_id)
        .filter(CaseAssignment.user_id == user.id)
        .all()
    }

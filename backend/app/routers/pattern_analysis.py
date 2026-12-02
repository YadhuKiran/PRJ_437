from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..audit import audit
from ..auth import require_roles
from ..case_access import assigned_report_ids
from ..database import get_db
from ..models import Report, RiskAssessment, User
from ..pattern_analysis import explainable_patterns
from ..schemas import PatternAnalysisOut

router = APIRouter(prefix="/api/pattern-analysis", tags=["pattern-analysis"])


@router.get("", response_model=PatternAnalysisOut)
def pattern_analysis(
    staff: User = Depends(require_roles("admin", "case_handler", "viewer")),
    db: Session = Depends(get_db),
):
    allowed = assigned_report_ids(staff, db)
    reports = db.query(Report).order_by(Report.id.desc()).limit(200).all()
    if allowed is not None:
        reports = [report for report in reports if report.id in allowed]
    ids = [report.id for report in reports]
    assessments = (
        db.query(RiskAssessment)
        .filter(RiskAssessment.report_id.in_(ids))
        .all()
        if ids
        else []
    )
    result = explainable_patterns(reports, {item.report_id: item for item in assessments})
    audit(
        db,
        "pattern_analysis_viewed",
        actor_id=staff.id,
        actor_role=staff.role,
        details={"cases_analyzed": result["cases_analyzed"], "source": result["source"]},
    )
    return result

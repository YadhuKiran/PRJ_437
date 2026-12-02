"""Admin-only team workload and aggregate insights endpoints (counts only, no PII/narratives)."""
import csv
import datetime
import io
import statistics
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..audit import audit
from ..auth import require_roles
from ..config import JEV_MIN_CONFIDENCE
from ..database import get_db
from ..lifecycle import CLOSED_REASONS, final_band, is_report_overdue
from ..models import Report, RiskAssessment, User

router = APIRouter(prefix="/api/admin", tags=["admin-insights"])

_BAND_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}


@router.get("/workload", response_model=dict)
def team_workload(
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    staff = (
        db.query(User)
        .filter(User.role.in_(("admin", "case_handler")))
        .order_by(User.id.asc())
        .all()
    )
    reports = db.query(Report).all()
    assessments = {a.report_id: a for a in db.query(RiskAssessment).all()}
    cutoff_30d = datetime.datetime.utcnow() - datetime.timedelta(days=30)

    by_user: dict[int, list[Report]] = {u.id: [] for u in staff}
    unassigned_cases = []
    for r in reports:
        if r.assigned_to in by_user:
            by_user[r.assigned_to].append(r)
        elif r.status != "closed":
            unassigned_cases.append({
                "id": r.id,
                "case_id": r.case_id,
                "status": r.status,
                "sla_due_at": r.sla_due_at.isoformat() if r.sla_due_at else None,
            })

    handlers = []
    for u in staff:
        u_reports = by_user[u.id]
        open_count = sum(1 for r in u_reports if r.status != "closed")
        overdue_count = sum(
            1 for r in u_reports if is_report_overdue(r.sla_due_at, r.first_response_at, r.status)
        )
        needs_review_count = sum(
            1
            for r in u_reports
            if r.status != "closed"
            and assessments.get(r.id) is not None
            and bool(assessments[r.id].needs_review)
        )
        resp_mins = [
            max(0.0, (r.first_response_at - r.created_at).total_seconds() / 60.0)
            for r in u_reports
            if r.first_response_at and r.created_at
        ]
        avg_min = round(sum(resp_mins) / len(resp_mins), 1) if resp_mins else None
        med_min = round(statistics.median(resp_mins), 1) if resp_mins else None
        closed_30d = sum(
            1
            for r in u_reports
            if r.status == "closed" and r.closed_at is not None and r.closed_at >= cutoff_30d
        )
        handlers.append({
            "id": u.id,
            "username": u.username,
            "role": u.role,
            "is_active": bool(u.is_active),
            "is_available": bool(u.is_available),
            "last_assigned_at": u.last_assigned_at.isoformat() if u.last_assigned_at else None,
            "open_cases": open_count,
            "overdue_count": overdue_count,
            "needs_review_count": needs_review_count,
            "avg_first_response_minutes": avg_min,
            "median_first_response_minutes": med_min,
            "closed_last_30_days": closed_30d,
        })

    return {"handlers": handlers, "unassigned_cases": unassigned_cases}


class AvailabilityIn(BaseModel):
    is_available: bool


@router.get("/assignment-preview", response_model=dict)
def assignment_preview(
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    from ..assignment import _gather_candidates, rank_candidates

    candidates, _ = _gather_candidates(db, lock_rows=False)
    ranked = rank_candidates(candidates)
    for row in ranked:
        if row.get("last_assigned_at"):
            row["last_assigned_at"] = row["last_assigned_at"].isoformat()
    return {
        "next_assignee": ranked[0] if ranked else None,
        "candidates": ranked,
    }


@router.post("/auto-assign-unassigned", response_model=dict)
def sweep_auto_assign(
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    from ..assignment import auto_assign_report

    unassigned = (
        db.query(Report)
        .filter(Report.assigned_to.is_(None), Report.status != "closed")
        .order_by(Report.id.asc())
        .all()
    )
    assigned_count = 0
    for r in unassigned:
        if auto_assign_report(db, r):
            assigned_count += 1
    remaining = (
        db.query(Report)
        .filter(Report.assigned_to.is_(None), Report.status != "closed")
        .count()
    )
    audit(
        db,
        "auto_assign_sweep",
        actor_id=admin.id,
        actor_role=admin.role,
        details={"assigned_count": assigned_count, "remaining_unassigned": remaining},
    )
    return {"assigned_count": assigned_count, "remaining_unassigned": remaining}


@router.patch("/staff/{user_id}/availability", response_model=dict)
def set_staff_availability(
    user_id: int,
    body: AvailabilityIn,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="User not found")
    u.is_available = bool(body.is_available)
    db.commit()
    audit(
        db,
        "staff_availability_updated",
        actor_id=admin.id,
        actor_role=admin.role,
        details={"target_user_id": u.id, "is_available": u.is_available},
    )
    return {"id": u.id, "username": u.username, "is_available": bool(u.is_available)}


def _compute_insights(db: Session) -> dict:
    now = datetime.datetime.utcnow()
    reports = db.query(Report).all()
    assessments = {a.report_id: a for a in db.query(RiskAssessment).all()}

    total = len(reports)
    unassigned_high = 0
    overdue_count = 0
    needs_review_count = 0
    sla_past_due_total = 0
    sla_compliant = 0
    resp_mins: list[float] = []
    by_band = {"HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNASSESSED": 0}
    by_status = {"new": 0, "under_review": 0, "closed": 0}
    closed_reason_dist: dict[str, int] = {k: 0 for k in CLOSED_REASONS}

    # 14-day daily buckets
    day_keys = [(now - datetime.timedelta(days=i)).strftime("%Y-%m-%d") for i in range(13, -1, -1)]
    per_day: dict[str, int] = {d: 0 for d in day_keys}

    analysed_count = 0
    overridden_count = 0
    override_up = 0
    override_down = 0

    jev_live = 0
    jev_offline = 0
    jev_unavailable = 0
    live_latencies: list[int] = []
    confs: list[float] = []
    low_conf_cases = 0
    disagree_cases = 0
    attention_flag_count = 0

    for r in reports:
        if r.status in by_status:
            by_status[r.status] += 1
        if r.created_at:
            d_str = r.created_at.strftime("%Y-%m-%d")
            if d_str in per_day:
                per_day[d_str] += 1
        if r.status == "closed" and r.closed_reason:
            closed_reason_dist[r.closed_reason] = closed_reason_dist.get(r.closed_reason, 0) + 1

        if is_report_overdue(r.sla_due_at, r.first_response_at, r.status, now=now):
            overdue_count += 1

        if r.sla_due_at is not None and r.sla_due_at < now:
            sla_past_due_total += 1
            if r.first_response_at is not None and r.first_response_at <= r.sla_due_at:
                sla_compliant += 1

        if r.first_response_at and r.created_at:
            resp_mins.append(max(0.0, (r.first_response_at - r.created_at).total_seconds() / 60.0))

        a = assessments.get(r.id)
        if not a or not a.risk_level or a.risk_level == "UNAVAILABLE":
            by_band["UNASSESSED"] += 1
            if a and a.jev_source == "unavailable":
                jev_unavailable += 1
        else:
            band = final_band(a)
            if band in by_band:
                by_band[band] += 1
            if band == "HIGH" and r.assigned_to is None and r.status != "closed":
                unassigned_high += 1

        if a and a.needs_review:
            needs_review_count += 1
        if a and a.attention_flag:
            attention_flag_count += 1

        if a and a.risk_level in _BAND_RANK:
            analysed_count += 1
            if a.human_override in _BAND_RANK:
                overridden_count += 1
                ai_r = _BAND_RANK[a.risk_level]
                hu_r = _BAND_RANK[a.human_override]
                if hu_r > ai_r:
                    override_up += 1
                elif hu_r < ai_r:
                    override_down += 1

            src = a.jev_source or "offline"
            if src == "live":
                jev_live += 1
                if isinstance(a.jev_latency_ms, int) and a.jev_latency_ms > 0:
                    live_latencies.append(a.jev_latency_ms)
            elif src == "unavailable":
                jev_unavailable += 1
            else:
                jev_offline += 1

            ans = a.jev_answers or {}
            case_low_conf = False
            for q in ans.values():
                if isinstance(q, dict) and isinstance(q.get("confidence"), (int, float)):
                    c = float(q["confidence"])
                    confs.append(c)
                    if c < JEV_MIN_CONFIDENCE:
                        case_low_conf = True
            if case_low_conf:
                low_conf_cases += 1
            if any("disagree" in str(rr).lower() for rr in (a.review_reasons or [])):
                disagree_cases += 1

    sla_pct = round((sla_compliant / sla_past_due_total) * 100, 1) if sla_past_due_total else 100.0
    median_resp = round(statistics.median(resp_mins), 1) if resp_mins else None
    agree_rate = (
        round(((analysed_count - overridden_count) / analysed_count) * 100, 1)
        if analysed_count
        else 100.0
    )

    jev_total = jev_live + jev_offline + jev_unavailable
    live_share = round((jev_live / jev_total) * 100, 1) if jev_total else 0.0
    offline_share = round((jev_offline / jev_total) * 100, 1) if jev_total else 0.0
    unavail_share = round((jev_unavailable / jev_total) * 100, 1) if jev_total else 0.0

    return {
        "total_cases": total,
        "unassigned_high_count": unassigned_high,
        "overdue_count": overdue_count,
        "needs_review_count": needs_review_count,
        "sla_compliance_pct": sla_pct,
        "median_first_response_minutes": median_resp,
        "by_band": by_band,
        "by_status": by_status,
        "human_vs_ai": {
            "total_analysed": analysed_count,
            "overridden_count": overridden_count,
            "agreement_rate": agree_rate,
            "override_up": override_up,
            "override_down": override_down,
        },
        "jev": {
            "live_share": live_share,
            "offline_share": offline_share,
            "unavailable_share": unavail_share,
            "live_count": jev_live,
            "offline_count": jev_offline,
            "unavailable_count": jev_unavailable,
            "avg_confidence": round(sum(confs) / len(confs), 3) if confs else None,
            "low_confidence_rate": round((low_conf_cases / analysed_count) * 100, 1) if analysed_count else 0.0,
            "jev_local_disagreement_rate": round((disagree_cases / analysed_count) * 100, 1) if analysed_count else 0.0,
            "avg_latency_ms": round(sum(live_latencies) / len(live_latencies), 1) if live_latencies else None,
            "attention_flag_count": attention_flag_count,
        },
        "closed_reason_distribution": closed_reason_dist,
        "cases_per_day": [{"date": d, "count": per_day[d]} for d in day_keys],
    }


@router.get("/insights", response_model=dict)
def get_insights(
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return _compute_insights(db)


@router.get("/export.csv")
def export_insights_csv(
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    data = _compute_insights(db)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["metric", "value"])
    for k, v in data.items():
        if isinstance(v, dict):
            for sub_k, sub_v in v.items():
                writer.writerow([f"{k}.{sub_k}", sub_v if sub_v is not None else ""])
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, dict) and "date" in item:
                    writer.writerow([f"cases_per_day.{item['date']}", item["count"]])
        else:
            writer.writerow([k, v if v is not None else ""])

    audit(
        db,
        "admin_insights_exported",
        actor_id=admin.id,
        actor_role=admin.role,
        details={"total_cases": data["total_cases"]},
    )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=safereport_insights.csv"},
    )

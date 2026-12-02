"""PDF, XLSX, and CSV exports for staff case briefs, caseloads, and admin management reports."""
from __future__ import annotations

import csv
import datetime
import io
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from ..audit import audit
from ..auth import require_roles
from ..database import get_db
from ..lifecycle import final_band, is_report_overdue, require_case_owner_or_admin
from ..models import (
    AuditLog,
    CaseEvent,
    CaseTask,
    ConsentRecord,
    EvalRun,
    Referral,
    Report,
    ReportField,
    RiskAssessment,
    User,
)
from ..priority import priority_score
from .admin_insights import _compute_insights, team_workload

router = APIRouter(tags=["exports"])

SHAREABLE_SCOPES = ("shelter", "legal", "medical", "other", "police")
_STYLES = getSampleStyleSheet()


def _tbl(data: list[list], col_widths=None) -> Table:
    t = Table(data, colWidths=col_widths, repeatRows=1)
    t.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0F2440")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ])
    )
    return t


def _build_pdf(story: list, footer_text: str) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=42)

    def _draw_footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#4B5563"))
        canvas.drawString(36, 22, footer_text[:130])
        canvas.drawRightString(A4[0] - 36, 22, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    return buf.getvalue()


@router.get("/api/reports/{report_id}/export/brief.pdf")
def export_case_brief_pdf(
    report_id: int,
    mode: str = Query("internal"),
    scope: str = Query("shelter"),
    imminent_danger_override: bool = Query(False),
    override_reason: str = Query(""),
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    m = (mode or "internal").strip().lower()
    if m not in ("internal", "shareable"):
        raise HTTPException(status_code=400, detail="mode must be internal or shareable")

    r = db.query(Report).filter(Report.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found")
    require_case_owner_or_admin(r, staff)

    sc = (scope or "").strip().lower()
    used_override = False
    if m == "shareable":
        if sc not in SHAREABLE_SCOPES:
            raise HTTPException(status_code=400, detail=f"scope must be one of: {', '.join(SHAREABLE_SCOPES)}")
        latest_consent = (
            db.query(ConsentRecord)
            .filter(ConsentRecord.report_id == r.id, ConsentRecord.scope == sc)
            .order_by(ConsentRecord.id.desc())
            .first()
        )
        if not latest_consent or latest_consent.status != "granted":
            if staff.role == "admin" and imminent_danger_override and len((override_reason or "").strip()) >= 10:
                used_override = True
            else:
                raise HTTPException(
                    status_code=409,
                    detail=f"Shareable brief requires granted consent for scope '{sc}' (or admin imminent_danger_override with >=10 char reason).",
                )

    ra = db.query(RiskAssessment).filter(RiskAssessment.report_id == r.id).first()
    fields = db.query(ReportField).filter(ReportField.report_id == r.id).order_by(ReportField.id.asc()).all()
    tasks = db.query(CaseTask).filter(CaseTask.report_id == r.id).order_by(CaseTask.id.asc()).all()
    refs = db.query(Referral).filter(Referral.report_id == r.id).order_by(Referral.id.asc()).all()
    consents = db.query(ConsentRecord).filter(ConsentRecord.report_id == r.id).order_by(ConsentRecord.id.asc()).all()
    events = db.query(CaseEvent).filter(CaseEvent.report_id == r.id).order_by(CaseEvent.id.asc()).all()
    users = {u.id: u.username for u in db.query(User).all()}

    export_id = uuid.uuid4().hex[:10].upper()
    now_str = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    band = final_band(ra) or "UNASSESSED"
    status_disp = "Solved" if r.status == "closed" else r.status.replace("_", " ")

    story = [
        Paragraph(f"<b>SafeReport Case Brief ({m.upper()}) - {r.case_id}</b>", _STYLES["Heading2"]),
        Spacer(1, 6),
        _tbl([
            ["Case ID", "Created", "Status", "Owner", "SLA Due", "Final Band"],
            [
                r.case_id,
                r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else "",
                status_disp,
                users.get(r.assigned_to, "Unassigned") if r.assigned_to else "Unassigned",
                r.sla_due_at.strftime("%Y-%m-%d %H:%M") if r.sla_due_at else "-",
                f"{band} ({ra.risk_score})" if (ra and ra.risk_score is not None) else band,
            ],
        ]),
        Spacer(1, 10),
    ]

    # Extracted fields (shareable omits contact/address fields)
    vis_fields = [
        f for f in fields
        if f.status != "rejected" and (m == "internal" or f.field not in ("contact_phone", "contact_email", "incident_address"))
    ]
    if vis_fields:
        story.append(Paragraph("<b>Structured Fields</b>", _STYLES["Heading4"]))
        story.append(
            _tbl([["Field", "Value", "Confidence", "Source", "Status"]] + [
                [f.field, f.value, f"{int(round((f.confidence or 0) * 100))}%", f.source, f.status]
                for f in vis_fields
            ])
        )
        story.append(Spacer(1, 10))

    if m == "internal":
        story.append(Paragraph("<b>Incident Narrative (Internal Only)</b>", _STYLES["Heading4"]))
        story.append(Paragraph((r.description or "").replace("&", "&amp;").replace("<", "&lt;"), _STYLES["Normal"]))
        story.append(Spacer(1, 10))
    else:
        story.append(Paragraph("<b>Redacted Summary (Shareable)</b>", _STYLES["Heading4"]))
        story.append(Paragraph((ra.ai_summary if ra and ra.ai_summary else "Summary unavailable").replace("&", "&amp;").replace("<", "&lt;"), _STYLES["Normal"]))
        story.append(Spacer(1, 10))

    if ra:
        ti = ra.threat_indicators or {}
        reasons = ti.get("reasons") or []
        story.append(Paragraph("<b>Deterministic Score Breakdown</b>", _STYLES["Heading4"]))
        story.append(_tbl([["Metric", "Value"], ["Risk Score", str(ra.risk_score)], ["Risk Level", str(ra.risk_level)], ["Reasons", ", ".join(reasons) or "None"]]))
        story.append(Spacer(1, 10))

        jev_ans = ra.jev_answers or {}
        if jev_ans:
            story.append(Paragraph("<b>Jev Decision-Support Answers</b>", _STYLES["Heading4"]))
            story.append(
                _tbl([["Question", "Answer", "Confidence", "Source", "Model"]] + [
                    [
                        qid,
                        str(v.get("answer", "")),
                        f"{int(round(v['confidence'] * 100))}%" if isinstance(v.get("confidence"), (int, float)) else "-",
                        str(ra.jev_source or "offline"),
                        str(ra.jev_model or "local-rules"),
                    ]
                    for qid, v in jev_ans.items()
                ])
            )
            story.append(Spacer(1, 10))

        if m == "internal" and ra.trace:
            story.append(Paragraph("<b>Decision Trace</b>", _STYLES["Heading4"]))
            story.append(
                _tbl([["Step", "Source", "Detail"]] + [
                    [str(st.get("step", "")), str(st.get("source", "")), str(st.get("detail", ""))]
                    for st in ra.trace
                ])
            )
            story.append(Spacer(1, 10))

        if ra.human_override:
            story.append(Paragraph(f"<b>Human Override:</b> {ra.human_override} - {ra.override_reason or ''}", _STYLES["Normal"]))
            story.append(Spacer(1, 8))

    if m == "internal":
        if tasks:
            story.append(Paragraph("<b>Case Tasks</b>", _STYLES["Heading4"]))
            story.append(_tbl([["Title", "Status"]] + [[t.title, t.status] for t in tasks]))
            story.append(Spacer(1, 8))
        if refs:
            story.append(Paragraph("<b>Referrals</b>", _STYLES["Heading4"]))
            story.append(_tbl([["Type", "Organization", "Status"]] + [[rf.type, rf.organization, rf.status] for rf in refs]))
            story.append(Spacer(1, 8))
        if consents:
            story.append(Paragraph("<b>Consent Records</b>", _STYLES["Heading4"]))
            story.append(_tbl([["Scope", "Status", "Recorded At"]] + [[c.scope, c.status, c.recorded_at.strftime("%Y-%m-%d %H:%M") if c.recorded_at else ""] for c in consents]))
            story.append(Spacer(1, 8))
        if events:
            story.append(Paragraph("<b>Event Timeline (Metadata)</b>", _STYLES["Heading4"]))
            story.append(_tbl([["Time", "Event", "Actor"]] + [[e.created_at.strftime("%Y-%m-%d %H:%M") if e.created_at else "", e.event_type, users.get(e.actor_id, "system") if e.actor_id else "system"] for e in events[:30]]))

    footer = f"CONFIDENTIAL | Export {export_id} | {now_str} | By {staff.username}"
    if m == "shareable":
        footer += f" | Consent scope: {sc}" + (" (imminent override)" if used_override else "")

    pdf_bytes = _build_pdf(story, footer)
    audit(
        db,
        "case_brief_exported",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=r.id,
        details={
            "case_id": r.case_id,
            "mode": m,
            "scope": sc if m == "shareable" else None,
            "export_id": export_id,
            "imminent_danger_override": used_override,
        },
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{r.case_id}_{m}_brief.pdf"'},
    )


def _caseload_rows(db: Session, target_user_id: int) -> list[list]:
    reports = db.query(Report).filter(Report.assigned_to == target_user_id).order_by(Report.id.desc()).all()
    assessments = {a.report_id: a for a in db.query(RiskAssessment).all()}
    ref_counts: dict[int, int] = {}
    for rf in db.query(Referral.report_id).all():
        ref_counts[rf[0]] = ref_counts.get(rf[0], 0) + 1
    now = datetime.datetime.utcnow()
    rows = []
    for r in reports:
        a = assessments.get(r.id)
        band = final_band(a) or "UNASSESSED"
        od = is_report_overdue(r.sla_due_at, r.first_response_at, r.status)
        nr = bool(a.needs_review) if a else False
        ans = (a.jev_answers or {}) if a else {}
        urg = (ans.get("urgency") or {}).get("answer") if isinstance(ans.get("urgency"), dict) else None
        prio = priority_score({
            "risk_score": a.risk_score if a else None,
            "final_level": band,
            "jev_urgency": urg,
            "status": r.status,
            "first_response_at": r.first_response_at,
            "is_overdue": od,
            "sla_due_at": r.sla_due_at,
            "created_at": r.created_at,
            "attention_flag": bool(a.attention_flag) if a else False,
            "message_attention": bool(r.message_attention),
            "needs_review": nr,
            "reporter_updated": bool(r.reporter_updated),
        }, now=now)
        last_ev = db.query(CaseEvent).filter(CaseEvent.report_id == r.id).order_by(CaseEvent.id.desc()).first()
        rows.append([
            r.case_id,
            "Solved" if r.status == "closed" else r.status,
            band,
            a.risk_score if (a and a.risk_score is not None) else "",
            prio["score"],
            r.sla_due_at.isoformat() if r.sla_due_at else "",
            od,
            nr,
            last_ev.created_at.isoformat() if (last_ev and last_ev.created_at) else "",
            ref_counts.get(r.id, 0),
        ])
    return rows


@router.get("/api/staff/me/caseload.csv")
def export_caseload_csv(
    user_id: Optional[int] = Query(None),
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    target_id = staff.id
    if user_id is not None and user_id != staff.id:
        if staff.role != "admin":
            raise HTTPException(status_code=403, detail="Only admins can export another user's caseload")
        target_id = user_id

    rows = _caseload_rows(db, target_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["case_id", "status", "final_band", "risk_score", "priority_score", "sla_due", "overdue", "needs_review", "last_activity", "referrals_count"])
    w.writerows(rows)
    audit(db, "caseload_exported", actor_id=staff.id, actor_role=staff.role, details={"format": "csv", "target_user_id": target_id, "row_count": len(rows)})
    return Response(content=buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="caseload.csv"'})


@router.get("/api/staff/me/caseload.xlsx")
def export_caseload_xlsx(
    user_id: Optional[int] = Query(None),
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    target_id = staff.id
    if user_id is not None and user_id != staff.id:
        if staff.role != "admin":
            raise HTTPException(status_code=403, detail="Only admins can export another user's caseload")
        target_id = user_id

    rows = _caseload_rows(db, target_id)
    wb = Workbook()
    ws = wb.active
    ws.title = "Caseload"
    ws.append(["case_id", "status", "final_band", "risk_score", "priority_score", "sla_due", "overdue", "needs_review", "last_activity", "referrals_count"])
    for r in rows:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    audit(db, "caseload_exported", actor_id=staff.id, actor_role=staff.role, details={"format": "xlsx", "target_user_id": target_id, "row_count": len(rows)})
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="caseload.xlsx"'},
    )


@router.get("/api/admin/export/report.pdf")
def export_admin_report_pdf(
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    ins = _compute_insights(db)
    wl = team_workload(admin=admin, db=db)
    latest_eval = db.query(EvalRun).order_by(EvalRun.id.desc()).first()
    now_str = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    export_id = uuid.uuid4().hex[:10].upper()

    story = [
        Paragraph("<b>SafeReport Management Summary Report</b>", _STYLES["Heading2"]),
        Paragraph(f"Generated at: {now_str}", _STYLES["Normal"]),
        Spacer(1, 8),
        _tbl([
            ["Total Cases", "Unassigned HIGH", "Overdue", "SLA Compliance", "Median First Response"],
            [
                str(ins["total_cases"]),
                str(ins["unassigned_high_count"]),
                str(ins["overdue_count"]),
                f"{ins['sla_compliance_pct']}%",
                f"{ins['median_first_response_minutes']}m" if ins["median_first_response_minutes"] is not None else "-",
            ],
        ]),
        Spacer(1, 10),
        Paragraph("<b>Auto-Assignment Rule</b>: Fewest open cases, then most solved cases, then least recently assigned, then lowest user ID.", _STYLES["Normal"]),
        Spacer(1, 10),
        Paragraph("<b>Team Workload</b>", _STYLES["Heading4"]),
        _tbl([["Username", "Role", "Open", "Overdue", "Needs Review", "Solved (30d)"]] + [
            [h["username"], h["role"], str(h["open_cases"]), str(h["overdue_count"]), str(h["needs_review_count"]), str(h["closed_last_30_days"])]
            for h in wl["handlers"]
        ]),
        Spacer(1, 10),
        Paragraph("<b>Human vs AI &amp; Jev Health</b>", _STYLES["Heading4"]),
        _tbl([
            ["Agreement Rate", "Overridden", "Jev Live Share", "Offline Share", "Avg Confidence", "Avg Latency"],
            [
                f"{ins['human_vs_ai']['agreement_rate']}%",
                str(ins["human_vs_ai"]["overridden_count"]),
                f"{ins['jev']['live_share']}%",
                f"{ins['jev']['offline_share']}%",
                str(ins["jev"]["avg_confidence"]) if ins["jev"]["avg_confidence"] is not None else "-",
                f"{ins['jev']['avg_latency_ms']}ms" if ins["jev"]["avg_latency_ms"] is not None else "-",
            ],
        ]),
    ]

    if latest_eval:
        m = latest_eval.metrics or {}
        story.append(Spacer(1, 10))
        story.append(Paragraph("<b>Latest Evaluation Run</b>", _STYLES["Heading4"]))
        story.append(_tbl([
            ["Provider", "Cases (N)", "Level Accuracy", "HIGH Recall", "Ran At"],
            [
                latest_eval.provider,
                str(latest_eval.n),
                f"{round((m.get('level_accuracy') or 0) * 100, 1)}%",
                f"{round((m.get('high_recall') or 0) * 100, 1)}%",
                latest_eval.ran_at.strftime("%Y-%m-%d %H:%M") if latest_eval.ran_at else "",
            ],
        ]))

    pdf_bytes = _build_pdf(story, f"CONFIDENTIAL | Admin Export {export_id} | {now_str} | By {admin.username}")
    audit(db, "admin_report_exported", actor_id=admin.id, actor_role=admin.role, details={"format": "pdf", "export_id": export_id})
    return Response(content=pdf_bytes, media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="safereport_management_report.pdf"'})


@router.get("/api/admin/export/workbook.xlsx")
def export_admin_workbook_xlsx(
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    ins = _compute_insights(db)
    wl = team_workload(admin=admin, db=db)
    reports = db.query(Report).order_by(Report.id.desc()).all()
    ras = db.query(RiskAssessment).order_by(RiskAssessment.id.desc()).all()
    audits = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(1000).all()

    wb = Workbook()
    ws_sum = wb.active
    ws_sum.title = "Summary"
    ws_sum.append(["Metric", "Value"])
    for k in ("total_cases", "unassigned_high_count", "overdue_count", "needs_review_count", "sla_compliance_pct", "median_first_response_minutes"):
        ws_sum.append([k, ins.get(k)])

    ws_wl = wb.create_sheet("Workload")
    ws_wl.append(["id", "username", "role", "open_cases", "overdue_count", "needs_review_count", "closed_last_30_days"])
    for h in wl["handlers"]:
        ws_wl.append([h["id"], h["username"], h["role"], h["open_cases"], h["overdue_count"], h["needs_review_count"], h["closed_last_30_days"]])

    ws_cases = wb.create_sheet("Cases")
    ws_cases.append(["id", "case_id", "reporter_type", "status", "assigned_to", "sla_due_at", "closed_reason", "created_at"])
    for r in reports:
        ws_cases.append([r.id, r.case_id, r.reporter_type, "Solved" if r.status == "closed" else r.status, r.assigned_to, r.sla_due_at.isoformat() if r.sla_due_at else "", r.closed_reason or "", r.created_at.isoformat() if r.created_at else ""])

    ws_dec = wb.create_sheet("Decisions")
    ws_dec.append(["report_id", "risk_score", "risk_level", "jev_source", "jev_model", "needs_review", "human_override"])
    for a in ras:
        ws_dec.append([a.report_id, a.risk_score, a.risk_level, a.jev_source, a.jev_model, bool(a.needs_review), a.human_override or ""])

    ws_aud = wb.create_sheet("Audit")
    ws_aud.append(["id", "actor_id", "actor_role", "action", "report_id", "timestamp"])
    for al in audits:
        ws_aud.append([al.id, al.actor_id, al.actor_role, al.action, al.report_id, al.timestamp.isoformat() if al.timestamp else ""])

    out = io.BytesIO()
    wb.save(out)
    audit(db, "admin_workbook_exported", actor_id=admin.id, actor_role=admin.role, details={"format": "xlsx", "cases": len(reports), "audits": len(audits)})
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="safereport_workbook.xlsx"'},
    )


@router.get("/api/admin/export/audit.csv")
def export_admin_audit_csv(
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    audits = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(1000).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "actor_id", "actor_role", "action", "report_id", "timestamp"])
    for al in audits:
        w.writerow([al.id, al.actor_id, al.actor_role, al.action, al.report_id, al.timestamp.isoformat() if al.timestamp else ""])
    audit(db, "admin_audit_exported", actor_id=admin.id, actor_role=admin.role, details={"format": "csv", "row_count": len(audits)})
    return Response(content=buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="safereport_audit.csv"'})

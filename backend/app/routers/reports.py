"""Existing case-management: victim/anonymous reporting + staff case views."""
import datetime
import json
import random
import secrets
import time
from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel
from ..database import get_db
from ..models import (
    CaseEvent, CaseMessage, CaseNote, ConsentRecord, InfoRequest, Referral,
    Report, ReportField, ReportRevision, RiskAssessment, User,
)
from ..schemas import ReportCreate, ReportOut, ReportDetail
from ..auth import require_roles, hash_password
from ..audit import audit
from ..lifecycle import (
    CLOSED_REASONS,
    check_and_record_overdue,
    compute_sla_due,
    final_band,
    is_report_overdue,
    mark_first_response_if_owner,
    record_event,
    require_case_owner_or_admin,
)
from ..rate_limit import get_client_ip
from ..retention import purge_expired_closed_reports

router = APIRouter(prefix="/api/reports", tags=["reports"])

STATUS_FLOW = ["new", "under_review", "closed"]
_WORDS = (
    "amber", "birch", "brook", "cedar", "cloud", "coral", "dawn", "fern",
    "field", "finch", "frost", "grove", "haven", "hazel", "heron", "larch",
    "linen", "maple", "meadow", "mist", "moss", "oak", "olive", "pearl",
    "pine", "rain", "reed", "river", "sage", "stone", "stream", "willow",
)


class StatusIn(BaseModel):
    status: str
    closed_reason: Optional[str] = None


class WithdrawIn(BaseModel):
    passphrase: str = ""


class ReporterMessageIn(BaseModel):
    body: str


class ReporterDetailsPatchIn(BaseModel):
    description: Optional[str] = None
    location: Optional[str] = None
    incident_date: Optional[str] = None
    contact: Optional[str] = None
    safe_to_call: Optional[bool] = None
    safe_to_text: Optional[bool] = None
    safe_to_email: Optional[bool] = None
    best_time: Optional[str] = None


_MSG_RATE: dict[str, list[float]] = {}
MSG_RATE_LIMIT = 20


def _check_msg_rate(ip: str):
    now = time.monotonic()
    hits = [t for t in _MSG_RATE.get(ip, []) if now - t < RATE_WINDOW_S]
    if len(hits) >= MSG_RATE_LIMIT:
        raise HTTPException(
            status_code=429,
            detail="Too many requests right now. Please wait a minute and try again.",
        )
    hits.append(now)
    _MSG_RATE[ip] = hits


def _gen_passphrase() -> str:
    return "-".join(secrets.choice(_WORDS) for _ in range(3))


# ---- Simple in-memory rate limiter (stdlib only, Replit-safe) ----
# 10 public submissions per IP per 60s sliding window. Resets on reboot,
# which is fine for abuse-throttling (not billing).
_RATE: dict[str, list[float]] = {}
RATE_LIMIT = 10
RATE_WINDOW_S = 60.0


def _check_rate(ip: str):
    now = time.monotonic()
    hits = _RATE.get(ip, [])
    hits = [t for t in hits if now - t < RATE_WINDOW_S]
    if len(hits) >= RATE_LIMIT:
        raise HTTPException(
            status_code=429,
            detail="Too many reports right now. Please wait a minute and try again.",
        )
    hits.append(now)
    _RATE[ip] = hits


def _gen_case_id(db: Session) -> str:
    for _ in range(20):
        cid = f"SR-{random.randint(10000, 99999)}"
        if not db.query(Report).filter(Report.case_id == cid).first():
            return cid
    raise HTTPException(status_code=500, detail="Could not generate case id")


def _out(r: Report, users_map: dict[int, str] | None = None) -> dict:
    uname = users_map.get(r.assigned_to) if (users_map and r.assigned_to) else None
    return {
        "id": r.id,
        "case_id": r.case_id,
        "reporter_type": r.reporter_type,
        "location": r.location or "",
        "incident_date": r.incident_date or "",
        "status": r.status,
        "assigned_to": uname,
        "assigned_to_id": r.assigned_to,
        "assigned_at": r.assigned_at.isoformat() if r.assigned_at else None,
        "first_response_at": r.first_response_at.isoformat() if r.first_response_at else None,
        "sla_due_at": r.sla_due_at.isoformat() if r.sla_due_at else None,
        "is_overdue": is_report_overdue(r.sla_due_at, r.first_response_at, r.status),
        "closed_reason": r.closed_reason,
        "closed_at": r.closed_at.isoformat() if r.closed_at else None,
        "follow_up_at": r.follow_up_at.isoformat() if r.follow_up_at else None,
        "reporter_updated": bool(r.reporter_updated),
        "created_at": r.created_at.isoformat() if r.created_at else "",
    }


def _bg_extract(report_id: int) -> None:
    from ..database import SessionLocal
    from ..ai.extractor import persist_extracted_fields

    db = SessionLocal()
    try:
        r = db.query(Report).filter(Report.id == report_id).first()
        if r:
            persist_extracted_fields(db, r)
    except Exception:
        pass
    finally:
        db.close()


@router.post("", response_model=dict)
def submit_report(body: ReportCreate, request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Public endpoint. AI failure must NEVER block submission (AI runs separately)."""
    ip = get_client_ip(request)
    _check_rate(ip)
    if body.reporter_type not in ("victim", "anonymous", "third_party"):
        raise HTTPException(status_code=400, detail="Invalid reporter type")
    is_anon = body.reporter_type == "anonymous"
    contact = "" if is_anon else (body.contact or "")
    passphrase = _gen_passphrase()
    t_salt = secrets.token_hex(16)
    lat_c = round(body.loc_lat_coarse, 2) if body.loc_lat_coarse is not None else None
    lon_c = round(body.loc_lon_coarse, 2) if body.loc_lon_coarse is not None else None
    loc_city = (body.loc_city or "").strip()[:100]
    if not loc_city and lat_c is not None and lon_c is not None:
        try:
            from ..ai.extractor import nearest_city
            hit = nearest_city(lat_c, lon_c)
            if hit:
                loc_city = hit["city"]
        except Exception:
            pass
    loc_kind = (body.loc_kind or "").strip()[:30]
    if loc_kind not in ("incident", "reporter_current", ""):
        loc_kind = "incident"
    report = Report(
        case_id=_gen_case_id(db),
        reporter_type=body.reporter_type,
        contact=contact,
        safe_to_call=False if is_anon else bool(body.safe_to_call),
        safe_to_text=False if is_anon else bool(body.safe_to_text),
        safe_to_email=False if is_anon else bool(body.safe_to_email),
        best_time="" if is_anon else (body.best_time or "").strip()[:100],
        location=body.location or loc_city or "",
        loc_city=loc_city or None,
        loc_lat_coarse=lat_c,
        loc_lon_coarse=lon_c,
        loc_kind=loc_kind or None,
        loc_precise=(body.loc_precise or "").strip() or None,
        incident_date=body.incident_date or "",
        description=body.description.strip(),
        tracking_passphrase_hash=hash_password(passphrase, t_salt),
        tracking_salt=t_salt,
    )
    db.add(report)
    db.flush()
    report.sla_due_at = compute_sla_due(report.created_at, "MEDIUM")
    db.commit()
    db.refresh(report)
    background_tasks.add_task(_bg_extract, report.id)
    record_event(db, report.id, "created", actor_id=None, meta={"case_id": report.case_id, "reporter_type": report.reporter_type})
    # Audit WITHOUT narrative or passphrase: only ids and lengths.
    audit(db, "report_submitted", report_id=report.id,
          details={"case_id": report.case_id, "reporter_type": report.reporter_type,
                   "desc_chars": len(body.description)})
    try:
        from ..assignment import auto_assign_report
        auto_assign_report(db, report)
    except Exception:
        pass
    return {"id": report.id, "case_id": report.case_id, "status": report.status, "passphrase": passphrase}


@router.get("", response_model=dict)
def list_reports(staff: User = Depends(require_roles("admin", "case_handler", "viewer")),
                 db: Session = Depends(get_db),
                 page: int = Query(1, ge=1),
                 page_size: int = Query(20, ge=1, le=100),
                 assigned: Optional[str] = Query(None),
                 needs_review: Optional[bool] = Query(None),
                 overdue: Optional[bool] = Query(None),
                 follow_up_due: Optional[bool] = Query(None),
                 status: Optional[str] = Query(None),
                 level: Optional[str] = Query(None),
                 sort: Optional[str] = Query(None)):
    """Staff list, sorted with highest AI risk first or by explainable priority."""
    from sqlalchemy.orm import load_only
    from ..lifecycle import is_report_overdue
    from ..models import AuditLog, CaseEvent
    from ..priority import priority_score

    reports = (
        db.query(Report)
        .options(load_only(
            Report.id, Report.case_id, Report.reporter_type,
            Report.location, Report.incident_date, Report.status, Report.created_at,
            Report.assigned_to, Report.assigned_at, Report.first_response_at,
            Report.sla_due_at, Report.closed_reason, Report.closed_at,
            Report.follow_up_at, Report.reporter_updated, Report.message_attention,
        ))
        .order_by(Report.id.desc())
        .all()
    )
    now = datetime.datetime.utcnow()
    users_map = {u.id: u.username for u in db.query(User).all()}
    assessments = {a.report_id: a for a in db.query(RiskAssessment).all()}
    breached_ids = {
        rid
        for (rid,) in db.query(CaseEvent.report_id)
        .filter(CaseEvent.event_type == "sla_breached")
        .all()
    }
    new_breaches = False

    items = []
    for r in reports:
        a = assessments.get(r.id)
        is_od = is_report_overdue(r.sla_due_at, r.first_response_at, r.status)
        if is_od and r.id not in breached_ids:
            breached_ids.add(r.id)
            new_breaches = True
            db.add(CaseEvent(
                report_id=r.id,
                actor_id=None,
                event_type="sla_breached",
                meta={"sla_due_at": r.sla_due_at.isoformat() if r.sla_due_at else None},
            ))
            db.add(AuditLog(
                action="sla_breached",
                report_id=r.id,
                details={"case_id": r.case_id},
            ))
        f_level = final_band(a)
        nr = bool(a.needs_review) if (a and a.needs_review is not None) else False
        fu_due = r.follow_up_at is not None and r.follow_up_at <= now and r.status != "closed"
        ans = (a.jev_answers or {}) if a else {}
        urg = (ans.get("urgency") or {}).get("answer") if isinstance(ans.get("urgency"), dict) else None
        pwy = (ans.get("support_pathway") or {}).get("answer") if isinstance(ans.get("support_pathway"), dict) else None

        if assigned is not None:
            if assigned == "me" and r.assigned_to != staff.id:
                continue
            elif assigned == "unassigned" and r.assigned_to is not None:
                continue
            elif assigned not in ("me", "unassigned"):
                try:
                    if r.assigned_to != int(assigned):
                        continue
                except ValueError:
                    continue
        if needs_review is not None and nr != needs_review:
            continue
        if overdue is not None and is_od != overdue:
            continue
        if follow_up_due is not None and fu_due != follow_up_due:
            continue
        if status is not None and r.status != status:
            continue
        if level is not None and f_level != level.upper():
            continue

        row_dict = {
            **_out(r, users_map),
            "risk_score": (a.risk_score if (a and a.risk_score is not None) else -1),
            "risk_level": a.risk_level if a else None,
            "final_level": f_level,
            "needs_review": nr,
            "attention_flag": bool(a.attention_flag) if a else False,
            "message_attention": bool(r.message_attention),
            "analysis_stale": bool(a.stale) if a else False,
            "jev_urgency": urg,
            "jev_pathway": pwy,
        }
        prio = priority_score(
            {
                **row_dict,
                "risk_score": a.risk_score if a else None,
            },
            now=now,
        )
        row_dict["priority_score"] = prio["score"]
        row_dict["priority_reasons"] = prio["top_reasons"]
        items.append(row_dict)

    if (sort or "").strip().lower() == "priority":
        items.sort(key=lambda x: (x["priority_score"], x["risk_score"]), reverse=True)
    else:
        items.sort(key=lambda x: x["risk_score"], reverse=True)
    total = len(items)
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, pages)
    start = (page - 1) * page_size
    sliced = items[start:start + page_size]
    audit(db, "reports_listed", actor_id=staff.id, actor_role=staff.role,
          details={"count": len(sliced), "total": total, "page": page})
    return {"items": sliced, "total": total, "page": page,
            "page_size": page_size, "pages": pages}


def _verify_tracking(r: Report, passphrase: str) -> bool:
    if not r.tracking_passphrase_hash or not r.tracking_salt:
        return True
    cleaned = (passphrase or "").strip().lower()
    if not cleaned:
        return False
    return hash_password(cleaned, r.tracking_salt) == r.tracking_passphrase_hash


@router.get("/by-case/{case_id}", response_model=dict)
def victim_status(case_id: str, passphrase: str = Query(""), db: Session = Depends(get_db)):
    """Public: victim checks status by Case ID + passphrase. No narrative, no AI detail, no staff names."""
    r = db.query(Report).filter(Report.case_id == case_id).first()
    if not r or not _verify_tracking(r, passphrase):
        raise HTTPException(status_code=404, detail="Case not found")
    return {
        "case_id": r.case_id,
        "status": r.status,
        "assigned": r.assigned_to is not None,
    }


@router.get("/by-case/{case_id}/messages", response_model=list)
def reporter_list_messages(
    case_id: str,
    request: Request,
    passphrase: str = Query(""),
    db: Session = Depends(get_db),
):
    """Public: reporter reads message thread using Case ID + passphrase."""
    _check_msg_rate(get_client_ip(request))
    r = db.query(Report).filter(Report.case_id == case_id).first()
    if not r or not _verify_tracking(r, passphrase):
        raise HTTPException(status_code=404, detail="Case not found")
    rows = db.query(CaseMessage).filter(CaseMessage.report_id == r.id).order_by(CaseMessage.id.asc()).all()
    now = datetime.datetime.utcnow()
    dirty = False
    for m in rows:
        if m.sender == "staff" and m.read_at is None:
            m.read_at = now
            dirty = True
    if dirty:
        db.commit()
    return [
        {
            "id": m.id,
            "sender": m.sender,
            "message_type": getattr(m, "message_type", "text") or "text",
            "body": m.body,
            "created_at": m.created_at.isoformat() if m.created_at else "",
        }
        for m in rows
    ]


@router.post("/by-case/{case_id}/messages", response_model=dict)
def reporter_send_message(
    case_id: str,
    body: ReporterMessageIn,
    request: Request,
    passphrase: str = Query(""),
    db: Session = Depends(get_db),
):
    """Public: reporter sends a secure message using Case ID + passphrase."""
    _check_msg_rate(get_client_ip(request))
    r = db.query(Report).filter(Report.case_id == case_id).first()
    if not r or not _verify_tracking(r, passphrase):
        raise HTTPException(status_code=404, detail="Case not found")
    text = (body.body or "").strip()
    if not text or len(text) > 2000:
        raise HTTPException(status_code=400, detail="Message must be between 1 and 2000 characters")
    msg = CaseMessage(report_id=r.id, sender="reporter", message_type="text", body=text)
    db.add(msg)
    db.commit()
    db.refresh(msg)
    try:
        from ..ai.message_triage import triage_message
        tr = triage_message(text)
        msg.triage_urgency = tr["triage_urgency"]
        msg.triage_source = tr["triage_source"]
        msg.triage_confidence = tr["triage_confidence"]
        msg.triage_flags = tr["triage_flags"]
        nd_p = float((tr.get("triage_flags") or {}).get("new_danger_mentioned") or 0.0)
        if tr["triage_urgency"] == "urgent_safety" or nd_p >= 0.6:
            r.message_attention = True
        db.commit()
        record_event(
            db,
            r.id,
            "message_triaged",
            actor_id=None,
            meta={
                "message_id": msg.id,
                "triage_urgency": tr["triage_urgency"],
                "triage_source": tr["triage_source"],
            },
        )
    except Exception:
        pass
    record_event(
        db,
        r.id,
        "message_received",
        actor_id=None,
        meta={"message_id": msg.id, "body_chars": len(text)},
    )
    audit(
        db,
        "reporter_message_received",
        report_id=r.id,
        details={"case_id": r.case_id, "message_id": msg.id, "body_chars": len(text)},
    )
    return {
        "id": msg.id,
        "sender": msg.sender,
        "body": msg.body,
        "created_at": msg.created_at.isoformat() if msg.created_at else "",
    }


def _reporter_details_out(r: Report, db: Session) -> dict:
    open_reqs = (
        db.query(InfoRequest)
        .filter(InfoRequest.report_id == r.id, InfoRequest.status == "open")
        .order_by(InfoRequest.id.asc())
        .all()
    )
    return {
        "case_id": r.case_id,
        "reporter_type": r.reporter_type,
        "status": r.status,
        "description": r.description,
        "location": r.location or "",
        "incident_date": r.incident_date or "",
        "contact": r.contact or "",
        "safe_to_call": bool(r.safe_to_call),
        "safe_to_text": bool(r.safe_to_text),
        "safe_to_email": bool(r.safe_to_email),
        "best_time": r.best_time or "",
        "reporter_updated": bool(r.reporter_updated),
        "open_info_requests": [
            {
                "id": ir.id,
                "requested_fields": ir.requested_fields or [],
                "message": ir.message or "",
                "created_at": ir.created_at.isoformat() if ir.created_at else "",
            }
            for ir in open_reqs
        ],
    }


@router.get("/by-case/{case_id}/details", response_model=dict)
def reporter_get_details(
    case_id: str,
    request: Request,
    passphrase: str = Query(""),
    db: Session = Depends(get_db),
):
    """Public self-service: reporter views their own submission & open info requests."""
    _check_msg_rate(get_client_ip(request))
    r = db.query(Report).filter(Report.case_id == case_id).first()
    if not r or not _verify_tracking(r, passphrase):
        raise HTTPException(status_code=404, detail="Case not found")
    return _reporter_details_out(r, db)


@router.patch("/by-case/{case_id}/details", response_model=dict)
def reporter_edit_details(
    case_id: str,
    body: ReporterDetailsPatchIn,
    request: Request,
    passphrase: str = Query(""),
    db: Session = Depends(get_db),
):
    """Public self-service: reporter edits details, creates immutable ReportRevision, marks analysis stale."""
    _check_msg_rate(get_client_ip(request))
    r = db.query(Report).filter(Report.case_id == case_id).first()
    if not r or not _verify_tracking(r, passphrase):
        raise HTTPException(status_code=404, detail="Case not found")
    if r.status == "closed":
        raise HTTPException(status_code=409, detail="This report is closed and can no longer be edited.")

    updates: dict = {}
    if body.description is not None:
        desc = body.description.strip()
        if len(desc) < 10:
            raise HTTPException(status_code=400, detail="Description must be at least 10 characters")
        updates["description"] = desc
    if body.location is not None:
        updates["location"] = body.location.strip()[:255]
    if body.incident_date is not None:
        updates["incident_date"] = body.incident_date.strip()[:50]
    if body.contact is not None:
        updates["contact"] = body.contact.strip()[:255]
    if body.safe_to_call is not None:
        updates["safe_to_call"] = bool(body.safe_to_call)
    if body.safe_to_text is not None:
        updates["safe_to_text"] = bool(body.safe_to_text)
    if body.safe_to_email is not None:
        updates["safe_to_email"] = bool(body.safe_to_email)
    if body.best_time is not None:
        updates["best_time"] = body.best_time.strip()[:100]

    changed_fields: list[str] = []
    old_values: dict = {}
    new_values: dict = {}
    for k, new_val in updates.items():
        old_val = getattr(r, k)
        if old_val != new_val:
            changed_fields.append(k)
            old_values[k] = old_val
            new_values[k] = new_val
            setattr(r, k, new_val)

    if changed_fields:
        db.add(
            ReportRevision(
                report_id=r.id,
                source="reporter",
                changed_fields=changed_fields,
                old_values=json.dumps(old_values),
                new_values=json.dumps(new_values),
            )
        )
        r.reporter_updated = True
        ra = db.query(RiskAssessment).filter(RiskAssessment.report_id == r.id).first()
        if ra:
            ra.stale = True

        # Auto-answer matching open info requests
        supplied_info_keys: set[str] = set()
        if "location" in changed_fields:
            supplied_info_keys.update({"incident_city", "incident_locality"})
        if "incident_date" in changed_fields:
            supplied_info_keys.add("incident_date")
        if "contact" in changed_fields:
            supplied_info_keys.add("contact")
        if any(f in changed_fields for f in ("safe_to_call", "safe_to_text", "safe_to_email", "best_time")):
            supplied_info_keys.update({"safe_contact_preferences", "safe_channels"})
        if "description" in changed_fields:
            supplied_info_keys.update({"more_details", "details"})

        now = datetime.datetime.utcnow()
        for ir in db.query(InfoRequest).filter(InfoRequest.report_id == r.id, InfoRequest.status == "open").all():
            req_set = set(ir.requested_fields or [])
            if req_set & supplied_info_keys:
                ir.status = "answered"
                ir.answered_at = now

        db.commit()
        try:
            from ..ai.extractor import persist_extracted_fields
            persist_extracted_fields(db, r)
        except Exception:
            pass
        record_event(
            db,
            r.id,
            "reporter_updated",
            actor_id=None,
            meta={"changed_fields": changed_fields},
        )
        audit(
            db,
            "reporter_updated",
            report_id=r.id,
            details={"case_id": r.case_id, "changed_count": len(changed_fields), "changed_fields": changed_fields},
        )
    out = _reporter_details_out(r, db)
    out["changed_fields"] = changed_fields
    return out


@router.post("/by-case/{case_id}/withdraw", response_model=dict)
def withdraw_report(case_id: str, body: WithdrawIn, db: Session = Depends(get_db)):
    """Public: reporter withdraws their report using Case ID + passphrase."""
    r = db.query(Report).filter(Report.case_id == case_id).first()
    if not r or not _verify_tracking(r, body.passphrase):
        raise HTTPException(status_code=404, detail="Case not found")
    r.status = "closed"
    r.closed_reason = "reporter_withdrew"
    r.closed_at = datetime.datetime.utcnow()
    r.contact = ""
    r.safe_to_call = False
    r.safe_to_text = False
    r.safe_to_email = False
    r.best_time = ""
    r.loc_precise = ""
    r.loc_city = ""
    r.loc_lat_coarse = None
    r.loc_lon_coarse = None
    r.description = "[withdrawn by reporter]"
    db.query(ReportField).filter(ReportField.report_id == r.id).delete(synchronize_session=False)
    db.query(CaseNote).filter(CaseNote.report_id == r.id).delete(synchronize_session=False)
    db.query(CaseMessage).filter(CaseMessage.report_id == r.id).delete(synchronize_session=False)
    for ref in db.query(Referral).filter(Referral.report_id == r.id).all():
        ref.notes = ""
    for ir in db.query(InfoRequest).filter(InfoRequest.report_id == r.id).all():
        ir.message = ""
    for cr in db.query(ConsentRecord).filter(ConsentRecord.report_id == r.id).all():
        cr.note = ""
    for rev in db.query(ReportRevision).filter(ReportRevision.report_id == r.id).all():
        rev.old_values = "{}"
        rev.new_values = "{}"
    db.commit()
    record_event(db, r.id, "status_changed", actor_id=None, meta={"to": "closed", "reason": "reporter_withdrew"})
    audit(db, "report_withdrawn", report_id=r.id, details={"case_id": r.case_id})
    return {"case_id": r.case_id, "status": r.status}


@router.post("/admin/purge-expired", response_model=dict)
def admin_purge_expired(admin: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    deleted = purge_expired_closed_reports(db)
    return {"deleted": deleted}


@router.get("/{report_id}", response_model=dict)
def get_report(report_id: int, staff: User = Depends(require_roles("admin", "case_handler", "viewer")),
               db: Session = Depends(get_db)):
    r = db.query(Report).filter(Report.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found")
    if staff.role == "case_handler":
        require_case_owner_or_admin(r, staff)
    check_and_record_overdue(db, r)
    users_map = {u.id: u.username for u in db.query(User).all()}
    audit(db, "report_viewed", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id})
    # Viewers may see case metadata and AI results, but not sensitive source details.
    if staff.role == "viewer":
        return _out(r, users_map)
    auto_ev = (
        db.query(CaseEvent)
        .filter(CaseEvent.report_id == r.id, CaseEvent.event_type == "auto_assigned")
        .order_by(CaseEvent.id.desc())
        .first()
    )
    return {
        **_out(r, users_map),
        "contact": r.contact or "",
        "safe_to_call": bool(r.safe_to_call),
        "safe_to_text": bool(r.safe_to_text),
        "safe_to_email": bool(r.safe_to_email),
        "best_time": r.best_time or "",
        "description": r.description,
        "loc_city": r.loc_city or "",
        "loc_lat_coarse": r.loc_lat_coarse,
        "loc_lon_coarse": r.loc_lon_coarse,
        "loc_kind": r.loc_kind or "",
        "has_precise_location": bool(r.loc_precise),
        "message_attention": bool(r.message_attention),
        "auto_assign_meta": auto_ev.meta if auto_ev else None,
    }


@router.post("/{report_id}/reveal-precise-location", response_model=dict)
def reveal_precise_location(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    """Owner/admin only: reveals encrypted precise coordinates and writes metadata-only audit."""
    r = db.query(Report).filter(Report.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found")
    require_case_owner_or_admin(r, staff)
    record_event(db, r.id, "precise_location_viewed", actor_id=staff.id, meta={"has_precise": bool(r.loc_precise)})
    audit(
        db,
        "precise_location_viewed",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=r.id,
        details={"case_id": r.case_id, "has_precise": bool(r.loc_precise)},
    )
    return {"case_id": r.case_id, "loc_precise": r.loc_precise or ""}


@router.patch("/{report_id}/status", response_model=dict)
def update_status(report_id: int, body: StatusIn,
                  staff: User = Depends(require_roles("admin", "case_handler")),
                  db: Session = Depends(get_db)):
    """Case status workflow: new -> under_review -> closed.

    Handlers may only move forward on cases assigned to them; admins may move any direction (reopen).
    Closing requires a valid closed_reason.
    """
    target = (body.status or "").strip().lower()
    if target not in STATUS_FLOW:
        raise HTTPException(status_code=400, detail="status must be new, under_review or closed")
    r = db.query(Report).filter(Report.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found")
    require_case_owner_or_admin(r, staff)
    cur_idx = STATUS_FLOW.index(r.status) if r.status in STATUS_FLOW else 0
    new_idx = STATUS_FLOW.index(target)
    if staff.role != "admin" and new_idx < cur_idx:
        raise HTTPException(status_code=403, detail="Only admins can reopen cases")
    users_map = {u.id: u.username for u in db.query(User).all()}
    if r.status == target:
        return _out(r, users_map)

    if target == "closed":
        reason = (body.closed_reason or "").strip().lower()
        if reason not in CLOSED_REASONS:
            raise HTTPException(
                status_code=400,
                detail=f"closed_reason must be one of: {', '.join(CLOSED_REASONS)}",
            )
        r.closed_reason = reason
        r.closed_at = datetime.datetime.utcnow()
    elif r.status == "closed":
        # Admin reopen clears closed_reason and closed_at
        r.closed_reason = None
        r.closed_at = None

    old = r.status
    r.status = target
    mark_first_response_if_owner(r, staff)
    db.commit()
    db.refresh(r)
    meta = {"from": old, "to": target}
    if r.closed_reason:
        meta["closed_reason"] = r.closed_reason
    record_event(db, r.id, "status_changed", actor_id=staff.id, meta=meta)
    audit(db, "status_changed", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, **meta})
    return _out(r, users_map)

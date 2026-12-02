"""Phase 8A: Case tasks (playbook), follow-up, consent records, info requests, and revisions."""
import datetime
import json
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..audit import audit
from ..auth import require_roles
from ..database import get_db
from ..lifecycle import mark_first_response_if_owner, record_event, require_case_owner_or_admin
from ..models import (
    CaseLink, CaseMessage, CaseTask, ConsentRecord, InfoRequest,
    Report, ReportField, ReportRevision, RiskAssessment, User,
)

router = APIRouter(tags=["case-actions"])

TASK_STATUSES = ("todo", "done", "skipped")
CONSENT_SCOPES = ("police", "shelter", "legal", "medical", "other")
CONSENT_STATUSES = ("granted", "declined", "not_asked")
ALLOWED_INFO_FIELDS = (
    "incident_city",
    "incident_locality",
    "incident_date",
    "contact",
    "safe_contact_preferences",
    "more_details",
    "other",
)


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    due_at: Optional[str] = None


class TaskPatchIn(BaseModel):
    title: Optional[str] = None
    status: Optional[str] = None
    due_at: Optional[str] = None


class FollowUpIn(BaseModel):
    follow_up_at: Optional[str] = None


class ConsentIn(BaseModel):
    scope: str
    status: str
    note: Optional[str] = ""


class InfoRequestIn(BaseModel):
    requested_fields: List[str] = Field(min_length=1)
    message: Optional[str] = ""


class InfoRequestPatchIn(BaseModel):
    status: str


def _parse_dt(val: Optional[str]) -> Optional[datetime.datetime]:
    if not val:
        return None
    s = val.strip()
    if s.endswith("Z"):
        s = s[:-1]
    try:
        return datetime.datetime.fromisoformat(s)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid ISO datetime") from exc


def _report_or_404(db: Session, report_id: int) -> Report:
    r = db.query(Report).filter(Report.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found")
    return r


def _task_out(t: CaseTask) -> dict:
    return {
        "id": t.id,
        "report_id": t.report_id,
        "title": t.title,
        "status": t.status,
        "due_at": t.due_at.isoformat() if t.due_at else None,
        "completed_by": t.completed_by,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
        "created_by": t.created_by,
        "created_at": t.created_at.isoformat() if t.created_at else "",
    }


@router.get("/api/reports/{report_id}/tasks", response_model=list)
def list_tasks(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    rows = db.query(CaseTask).filter(CaseTask.report_id == r.id).order_by(CaseTask.id.asc()).all()
    return [_task_out(t) for t in rows]


@router.post("/api/reports/{report_id}/tasks", response_model=dict)
def create_task(
    report_id: int,
    body: TaskIn,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    task = CaseTask(
        report_id=r.id,
        title=body.title.strip(),
        status="todo",
        due_at=_parse_dt(body.due_at),
        created_by=staff.id,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    record_event(db, r.id, "task_added", actor_id=staff.id, meta={"task_id": task.id})
    audit(db, "task_added", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "task_id": task.id})
    return _task_out(task)


@router.patch("/api/reports/{report_id}/tasks/{tid}", response_model=dict)
def update_task(
    report_id: int,
    tid: int,
    body: TaskPatchIn,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    task = db.query(CaseTask).filter(CaseTask.id == tid, CaseTask.report_id == r.id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if body.title is not None:
        title = body.title.strip()
        if not title:
            raise HTTPException(status_code=400, detail="Title cannot be empty")
        task.title = title[:255]
    if body.due_at is not None:
        task.due_at = _parse_dt(body.due_at)
    if body.status is not None:
        st = body.status.strip().lower()
        if st not in TASK_STATUSES:
            raise HTTPException(status_code=400, detail="Invalid task status")
        task.status = st
        if st == "done":
            task.completed_by = staff.id
            task.completed_at = datetime.datetime.utcnow()
        else:
            task.completed_by = None
            task.completed_at = None
    db.commit()
    db.refresh(task)
    record_event(db, r.id, "task_updated", actor_id=staff.id, meta={"task_id": task.id, "status": task.status})
    audit(db, "task_updated", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "task_id": task.id, "status": task.status})
    return _task_out(task)


@router.patch("/api/reports/{report_id}/follow-up", response_model=dict)
def set_follow_up(
    report_id: int,
    body: FollowUpIn,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    r.follow_up_at = _parse_dt(body.follow_up_at)
    db.commit()
    db.refresh(r)
    iso = r.follow_up_at.isoformat() if r.follow_up_at else None
    record_event(db, r.id, "follow_up_scheduled", actor_id=staff.id, meta={"follow_up_at": iso})
    audit(db, "follow_up_scheduled", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "follow_up_at": iso})
    return {"id": r.id, "case_id": r.case_id, "follow_up_at": iso}


@router.get("/api/reports/{report_id}/consents", response_model=list)
def list_consents(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    rows = db.query(ConsentRecord).filter(ConsentRecord.report_id == r.id).order_by(ConsentRecord.id.asc()).all()
    return [
        {
            "id": c.id,
            "report_id": c.report_id,
            "scope": c.scope,
            "status": c.status,
            "recorded_by": c.recorded_by,
            "recorded_at": c.recorded_at.isoformat() if c.recorded_at else "",
            "note": c.note or "",
        }
        for c in rows
    ]


@router.post("/api/reports/{report_id}/consents", response_model=dict)
def record_consent(
    report_id: int,
    body: ConsentIn,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    scope = body.scope.strip().lower()
    st = body.status.strip().lower()
    if scope not in CONSENT_SCOPES:
        raise HTTPException(status_code=400, detail="Invalid consent scope")
    if st not in CONSENT_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid consent status")
    rec = ConsentRecord(
        report_id=r.id,
        scope=scope,
        status=st,
        recorded_by=staff.id,
        note=(body.note or "").strip(),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    record_event(db, r.id, "consent_recorded", actor_id=staff.id, meta={"scope": scope, "status": st})
    audit(db, "consent_recorded", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "scope": scope, "status": st})
    return {
        "id": rec.id,
        "report_id": rec.report_id,
        "scope": rec.scope,
        "status": rec.status,
        "recorded_by": rec.recorded_by,
        "recorded_at": rec.recorded_at.isoformat() if rec.recorded_at else "",
        "note": rec.note or "",
    }


@router.get("/api/reports/{report_id}/info-requests", response_model=list)
def list_info_requests(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    rows = db.query(InfoRequest).filter(InfoRequest.report_id == r.id).order_by(InfoRequest.id.desc()).all()
    return [
        {
            "id": x.id,
            "report_id": x.report_id,
            "created_by": x.created_by,
            "requested_fields": x.requested_fields or [],
            "message": x.message or "",
            "status": x.status,
            "created_at": x.created_at.isoformat() if x.created_at else "",
            "answered_at": x.answered_at.isoformat() if x.answered_at else None,
        }
        for x in rows
    ]


@router.post("/api/reports/{report_id}/info-requests", response_model=dict)
def create_info_request(
    report_id: int,
    body: InfoRequestIn,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    fields = [f.strip() for f in body.requested_fields if f.strip() in ALLOWED_INFO_FIELDS]
    if not fields:
        raise HTTPException(status_code=400, detail="Select at least one valid field to request")
    req_row = InfoRequest(
        report_id=r.id,
        created_by=staff.id,
        requested_fields=fields,
        message=(body.message or "").strip(),
        status="open",
    )
    db.add(req_row)
    pretty_fields = ", ".join(f.replace("_", " ") for f in fields)
    thread_text = f"Information requested ({pretty_fields})."
    if req_row.message:
        thread_text = f"{thread_text} {req_row.message}"
    db.add(CaseMessage(report_id=r.id, sender="staff", body=thread_text))
    mark_first_response_if_owner(r, staff)
    db.commit()
    db.refresh(req_row)
    record_event(db, r.id, "info_requested", actor_id=staff.id,
                 meta={"info_request_id": req_row.id, "requested_fields": fields})
    audit(db, "info_requested", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "info_request_id": req_row.id, "requested_fields": fields})
    return {
        "id": req_row.id,
        "report_id": req_row.report_id,
        "created_by": req_row.created_by,
        "requested_fields": req_row.requested_fields,
        "message": req_row.message or "",
        "status": req_row.status,
        "created_at": req_row.created_at.isoformat() if req_row.created_at else "",
        "answered_at": None,
    }


@router.patch("/api/reports/{report_id}/info-requests/{req_id}", response_model=dict)
def update_info_request(
    report_id: int,
    req_id: int,
    body: InfoRequestPatchIn,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    row = db.query(InfoRequest).filter(InfoRequest.id == req_id, InfoRequest.report_id == r.id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Information request not found")
    st = body.status.strip().lower()
    if st != "cancelled":
        raise HTTPException(status_code=400, detail="Only cancellation is supported by staff")
    row.status = "cancelled"
    db.commit()
    db.refresh(row)
    record_event(db, r.id, "info_request_cancelled", actor_id=staff.id, meta={"info_request_id": row.id})
    audit(db, "info_request_cancelled", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "info_request_id": row.id})
    return {"id": row.id, "status": row.status}


@router.get("/api/reports/{report_id}/revisions", response_model=list)
def list_revisions(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    rows = db.query(ReportRevision).filter(ReportRevision.report_id == r.id).order_by(ReportRevision.id.desc()).all()
    out = []
    for rev in rows:
        try:
            old_v = json.loads(rev.old_values)
        except Exception:
            old_v = {}
        try:
            new_v = json.loads(rev.new_values)
        except Exception:
            new_v = {}
        out.append({
            "id": rev.id,
            "report_id": rev.report_id,
            "source": rev.source,
            "changed_fields": rev.changed_fields or [],
            "old_values": old_v,
            "new_values": new_v,
            "created_at": rev.created_at.isoformat() if rev.created_at else "",
        })
    return out


class FieldPatchIn(BaseModel):
    status: str  # confirmed | edited | rejected
    value: Optional[str] = None


def _field_out(rf: ReportField) -> dict:
    return {
        "id": rf.id,
        "report_id": rf.report_id,
        "field": rf.field,
        "value": rf.value,
        "confidence": rf.confidence,
        "source": rf.source,
        "status": rf.status,
        "char_start": rf.char_start,
        "char_end": rf.char_end,
        "created_at": rf.created_at.isoformat() if rf.created_at else "",
        "updated_at": rf.updated_at.isoformat() if rf.updated_at else "",
    }


@router.get("/api/reports/{report_id}/fields", response_model=list)
def list_extracted_fields(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    rows = db.query(ReportField).filter(ReportField.report_id == r.id).order_by(ReportField.id.asc()).all()
    return [_field_out(rf) for rf in rows]


@router.patch("/api/reports/{report_id}/fields/{fid}", response_model=dict)
def update_extracted_field(
    report_id: int,
    fid: int,
    body: FieldPatchIn,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    rf = db.query(ReportField).filter(ReportField.id == fid, ReportField.report_id == r.id).first()
    if not rf:
        raise HTTPException(status_code=404, detail="Extracted field not found")
    st = (body.status or "").strip().lower()
    if st not in ("confirmed", "edited", "rejected"):
        raise HTTPException(status_code=400, detail="status must be confirmed, edited, or rejected")
    if st == "edited":
        if body.value is None or not body.value.strip():
            raise HTTPException(status_code=400, detail="value is required when status is edited")
        rf.value = body.value.strip()
        rf.source = "staff"
    rf.status = st
    rf.updated_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(rf)
    record_event(db, r.id, "field_reviewed", actor_id=staff.id, meta={"field": rf.field, "status": rf.status})
    audit(db, "field_reviewed", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "field": rf.field, "status": rf.status})
    return _field_out(rf)


@router.post("/api/reports/{report_id}/re-extract", response_model=list)
def re_extract_fields(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    from ..ai.extractor import persist_extracted_fields

    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    persist_extracted_fields(db, r)
    rows = db.query(ReportField).filter(ReportField.report_id == r.id).order_by(ReportField.id.asc()).all()
    record_event(db, r.id, "fields_re_extracted", actor_id=staff.id, meta={"count": len(rows)})
    audit(db, "fields_re_extracted", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "count": len(rows)})
    return [_field_out(rf) for rf in rows]


@router.post("/api/reports/{report_id}/acknowledge-messages", response_model=dict)
def acknowledge_messages(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    r.message_attention = False
    db.commit()
    record_event(db, r.id, "message_attention_acknowledged", actor_id=staff.id, meta={})
    audit(db, "message_attention_acknowledged", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id})
    return {"id": r.id, "message_attention": False}


class SupportCardIn(BaseModel):
    pathway: Optional[str] = None


@router.post("/api/reports/{report_id}/share-support-card", response_model=dict)
def share_support_card(
    report_id: int,
    body: SupportCardIn = SupportCardIn(),
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    from ..support_cards import build_support_card

    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    pathway = (body.pathway or "").strip().lower()
    if not pathway:
        ra = db.query(RiskAssessment).filter(RiskAssessment.report_id == r.id).first()
        if ra and isinstance(ra.jev_answers, dict):
            pathway = str((ra.jev_answers.get("support_pathway") or {}).get("answer") or "general")
    card = build_support_card(pathway or "general")
    msg = CaseMessage(
        report_id=r.id,
        sender="staff",
        message_type="resource_card",
        body=json.dumps(card),
    )
    db.add(msg)
    r.message_attention = False
    mark_first_response_if_owner(r, staff)
    db.commit()
    db.refresh(msg)
    record_event(db, r.id, "support_card_shared", actor_id=staff.id, meta={"pathway": card["pathway"], "message_id": msg.id})
    audit(db, "support_card_shared", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "pathway": card["pathway"], "message_id": msg.id})
    return {
        "id": msg.id,
        "report_id": msg.report_id,
        "sender": msg.sender,
        "message_type": msg.message_type,
        "body": msg.body,
        "created_at": msg.created_at.isoformat() if msg.created_at else "",
    }


class LinkPatchIn(BaseModel):
    status: str  # confirmed | dismissed


@router.get("/api/reports/{report_id}/links", response_model=list)
def list_case_links(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    from ..lifecycle import final_band

    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    rows = (
        db.query(CaseLink)
        .filter((CaseLink.report_a == r.id) | (CaseLink.report_b == r.id))
        .order_by(CaseLink.probability.desc(), CaseLink.id.desc())
        .all()
    )
    if not rows:
        return []
    other_ids = [lnk.report_b if lnk.report_a == r.id else lnk.report_a for lnk in rows]
    others = {rep.id: rep for rep in db.query(Report).filter(Report.id.in_(other_ids)).all()}
    ras = {a.report_id: a for a in db.query(RiskAssessment).filter(RiskAssessment.report_id.in_(other_ids)).all()}
    users = {u.id: u.username for u in db.query(User).all()}
    out = []
    for lnk in rows:
        oid = lnk.report_b if lnk.report_a == r.id else lnk.report_a
        o = others.get(oid)
        if not o:
            continue
        out.append({
            "id": lnk.id,
            "other_report_id": o.id,
            "other_case_id": o.case_id,
            "other_band": final_band(ras.get(o.id)),
            "other_status": o.status,
            "other_owner": users.get(o.assigned_to) if o.assigned_to else None,
            "source": lnk.source,
            "probability": lnk.probability,
            "status": lnk.status,
            "created_at": lnk.created_at.isoformat() if lnk.created_at else "",
        })
    return out


@router.patch("/api/reports/{report_id}/links/{lid}", response_model=dict)
def update_case_link(
    report_id: int,
    lid: int,
    body: LinkPatchIn,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    lnk = (
        db.query(CaseLink)
        .filter(CaseLink.id == lid, (CaseLink.report_a == r.id) | (CaseLink.report_b == r.id))
        .first()
    )
    if not lnk:
        raise HTTPException(status_code=404, detail="Case link not found")
    st = (body.status or "").strip().lower()
    if st not in ("confirmed", "dismissed"):
        raise HTTPException(status_code=400, detail="status must be confirmed or dismissed")
    lnk.status = st
    lnk.decided_by = staff.id
    lnk.decided_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(lnk)
    record_event(db, r.id, "case_link_updated", actor_id=staff.id, meta={"link_id": lnk.id, "status": st})
    audit(db, "case_link_updated", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "link_id": lnk.id, "status": st})
    return {"id": lnk.id, "status": lnk.status}

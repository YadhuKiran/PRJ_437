"""Case ownership, notes, referrals, messages, timeline, and staff roster endpoints."""
import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..audit import audit
from ..auth import require_roles
from ..database import get_db
from ..lifecycle import (
    REFERRAL_STATUSES,
    REFERRAL_TYPES,
    check_and_record_overdue,
    mark_first_response_if_owner,
    record_event,
    require_case_owner_or_admin,
)
from ..models import CaseEvent, CaseMessage, CaseNote, ConsentRecord, Referral, Report, User

router = APIRouter(tags=["case-lifecycle"])


class AssignIn(BaseModel):
    user_id: int
    reason: str = Field(min_length=5)


class NoteIn(BaseModel):
    body: str = Field(min_length=1)


class ReferralIn(BaseModel):
    type: str
    organization: str = Field(min_length=1, max_length=255)
    status: str = "planned"
    notes: Optional[str] = ""
    imminent_danger_override: bool = False
    override_reason: Optional[str] = None


class ReferralPatchIn(BaseModel):
    status: Optional[str] = None
    organization: Optional[str] = None
    notes: Optional[str] = None


class MessageIn(BaseModel):
    body: str = Field(min_length=1)


def _get_report_or_404(db: Session, report_id: int) -> Report:
    r = db.query(Report).filter(Report.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found")
    return r


@router.post("/api/reports/{report_id}/claim", response_model=dict)
def claim_case(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _get_report_or_404(db, report_id)
    if r.assigned_to is not None:
        raise HTTPException(status_code=409, detail="Case is already assigned")
    r.assigned_to = staff.id
    r.assigned_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(r)
    record_event(db, r.id, "claimed", actor_id=staff.id, meta={"assigned_to": staff.id})
    audit(db, "case_claimed", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "assigned_to": staff.id})
    return {
        "id": r.id,
        "case_id": r.case_id,
        "assigned_to": staff.username,
        "assigned_to_id": r.assigned_to,
        "assigned_at": r.assigned_at.isoformat() if r.assigned_at else None,
    }


@router.post("/api/reports/{report_id}/assign", response_model=dict)
def assign_case(
    report_id: int,
    body: AssignIn,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    r = _get_report_or_404(db, report_id)
    target = db.query(User).filter(User.id == body.user_id).first()
    if not target or target.role not in ("admin", "case_handler"):
        raise HTTPException(status_code=400, detail="Target user must be an admin or case_handler")
    prev_id = r.assigned_to
    ev_type = "reassigned" if prev_id is not None else "assigned"
    r.assigned_to = target.id
    r.assigned_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(r)
    meta = {
        "from_user_id": prev_id,
        "to_user_id": target.id,
        "reason": body.reason.strip(),
    }
    record_event(db, r.id, ev_type, actor_id=admin.id, meta=meta)
    audit(db, f"case_{ev_type}", actor_id=admin.id, actor_role=admin.role, report_id=r.id,
          details={"case_id": r.case_id, **meta})
    return {
        "id": r.id,
        "case_id": r.case_id,
        "assigned_to": target.username,
        "assigned_to_id": target.id,
        "assigned_at": r.assigned_at.isoformat() if r.assigned_at else None,
    }


@router.get("/api/reports/{report_id}/notes", response_model=list)
def list_notes(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _get_report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    rows = db.query(CaseNote).filter(CaseNote.report_id == r.id).order_by(CaseNote.id.asc()).all()
    users = {u.id: u.username for u in db.query(User).all()}
    return [
        {
            "id": n.id,
            "report_id": n.report_id,
            "author_id": n.author_id,
            "author": users.get(n.author_id, ""),
            "body": n.body,
            "created_at": n.created_at.isoformat() if n.created_at else "",
        }
        for n in rows
    ]


@router.post("/api/reports/{report_id}/notes", response_model=dict)
def add_note(
    report_id: int,
    body: NoteIn,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _get_report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    text = body.body.strip()
    note = CaseNote(report_id=r.id, author_id=staff.id, body=text)
    db.add(note)
    mark_first_response_if_owner(r, staff)
    db.commit()
    db.refresh(note)
    record_event(db, r.id, "note_added", actor_id=staff.id, meta={"note_id": note.id, "body_chars": len(text)})
    audit(db, "note_added", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "note_id": note.id, "body_chars": len(text)})
    return {
        "id": note.id,
        "report_id": note.report_id,
        "author_id": note.author_id,
        "author": staff.username,
        "body": note.body,
        "created_at": note.created_at.isoformat() if note.created_at else "",
    }


def _ref_out(ref: Referral) -> dict:
    return {
        "id": ref.id,
        "report_id": ref.report_id,
        "type": ref.type,
        "organization": ref.organization,
        "status": ref.status,
        "notes": ref.notes or "",
        "created_by": ref.created_by,
        "created_at": ref.created_at.isoformat() if ref.created_at else "",
        "updated_at": ref.updated_at.isoformat() if ref.updated_at else "",
    }


@router.get("/api/reports/{report_id}/referrals", response_model=list)
def list_referrals(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _get_report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    rows = db.query(Referral).filter(Referral.report_id == r.id).order_by(Referral.id.asc()).all()
    return [_ref_out(x) for x in rows]


@router.post("/api/reports/{report_id}/referrals", response_model=dict)
def add_referral(
    report_id: int,
    body: ReferralIn,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _get_report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    rtype = body.type.strip().lower()
    rstatus = body.status.strip().lower()
    if rtype not in REFERRAL_TYPES:
        raise HTTPException(status_code=400, detail="Invalid referral type")
    if rstatus not in REFERRAL_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid referral status")

    consent_mode = "not_required"
    if rtype == "police":
        latest_consent = (
            db.query(ConsentRecord)
            .filter(ConsentRecord.report_id == r.id, ConsentRecord.scope == "police")
            .order_by(ConsentRecord.id.desc())
            .first()
        )
        has_consent = latest_consent is not None and latest_consent.status == "granted"
        if has_consent:
            consent_mode = "granted"
        elif body.imminent_danger_override and len((body.override_reason or "").strip()) >= 10:
            consent_mode = "imminent_danger_override"
        else:
            raise HTTPException(
                status_code=409,
                detail="Police referral requires granted reporter consent for 'police', or imminent_danger_override=true with a reason (min 10 chars).",
            )

    ref = Referral(
        report_id=r.id,
        type=rtype,
        organization=body.organization.strip(),
        status=rstatus,
        notes=(body.notes or "").strip(),
        created_by=staff.id,
    )
    db.add(ref)
    db.commit()
    db.refresh(ref)
    meta = {"referral_id": ref.id, "type": ref.type, "status": ref.status, "consent_mode": consent_mode}
    record_event(db, r.id, "referral_added", actor_id=staff.id, meta=meta)
    audit(db, "referral_added", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, **meta})
    return _ref_out(ref)


@router.patch("/api/reports/{report_id}/referrals/{rid}", response_model=dict)
def update_referral(
    report_id: int,
    rid: int,
    body: ReferralPatchIn,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _get_report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    ref = db.query(Referral).filter(Referral.id == rid, Referral.report_id == r.id).first()
    if not ref:
        raise HTTPException(status_code=404, detail="Referral not found")
    if body.status is not None:
        st = body.status.strip().lower()
        if st not in REFERRAL_STATUSES:
            raise HTTPException(status_code=400, detail="Invalid referral status")
        ref.status = st
    if body.organization is not None:
        ref.organization = body.organization.strip()
    if body.notes is not None:
        ref.notes = body.notes.strip()
    ref.updated_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(ref)
    meta = {"referral_id": ref.id, "type": ref.type, "status": ref.status}
    record_event(db, r.id, "referral_updated", actor_id=staff.id, meta=meta)
    audit(db, "referral_updated", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, **meta})
    return _ref_out(ref)


@router.get("/api/reports/{report_id}/messages", response_model=list)
def list_messages(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _get_report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    rows = db.query(CaseMessage).filter(CaseMessage.report_id == r.id).order_by(CaseMessage.id.asc()).all()
    return [
        {
            "id": m.id,
            "report_id": m.report_id,
            "sender": m.sender,
            "message_type": getattr(m, "message_type", "text") or "text",
            "body": m.body,
            "triage_urgency": m.triage_urgency,
            "triage_source": m.triage_source,
            "triage_confidence": m.triage_confidence,
            "triage_flags": m.triage_flags or {},
            "created_at": m.created_at.isoformat() if m.created_at else "",
            "read_at": m.read_at.isoformat() if m.read_at else None,
        }
        for m in rows
    ]


@router.post("/api/reports/{report_id}/messages", response_model=dict)
def send_staff_message(
    report_id: int,
    body: MessageIn,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _get_report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    text = body.body.strip()
    msg = CaseMessage(report_id=r.id, sender="staff", message_type="text", body=text)
    db.add(msg)
    r.message_attention = False
    mark_first_response_if_owner(r, staff)
    db.commit()
    db.refresh(msg)
    record_event(db, r.id, "message_sent", actor_id=staff.id, meta={"message_id": msg.id, "body_chars": len(text)})
    audit(db, "message_sent", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "message_id": msg.id, "body_chars": len(text)})
    return {
        "id": msg.id,
        "report_id": msg.report_id,
        "sender": msg.sender,
        "body": msg.body,
        "created_at": msg.created_at.isoformat() if msg.created_at else "",
        "read_at": None,
    }


@router.get("/api/reports/{report_id}/timeline", response_model=list)
def get_timeline(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    r = _get_report_or_404(db, report_id)
    require_case_owner_or_admin(r, staff)
    check_and_record_overdue(db, r)
    rows = db.query(CaseEvent).filter(CaseEvent.report_id == r.id).order_by(CaseEvent.id.asc()).all()
    users = {u.id: u.username for u in db.query(User).all()}
    return [
        {
            "id": e.id,
            "report_id": e.report_id,
            "actor_id": e.actor_id,
            "actor": users.get(e.actor_id, "") if e.actor_id else None,
            "event_type": e.event_type,
            "meta": e.meta or {},
            "created_at": e.created_at.isoformat() if e.created_at else "",
        }
        for e in rows
    ]


@router.get("/api/staff", response_model=list)
def list_staff(
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    users = (
        db.query(User)
        .filter(User.role.in_(("admin", "case_handler")))
        .order_by(User.id.asc())
        .all()
    )
    open_reports = (
        db.query(Report.assigned_to)
        .filter(Report.status != "closed", Report.assigned_to.isnot(None))
        .all()
    )
    counts: dict[int, int] = {}
    for (uid,) in open_reports:
        counts[uid] = counts.get(uid, 0) + 1
    return [
        {
            "id": u.id,
            "username": u.username,
            "role": u.role,
            "open_case_count": counts.get(u.id, 0),
        }
        for u in users
    ]

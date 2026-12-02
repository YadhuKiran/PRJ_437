import json

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from .. import config
from ..audit import audit
from ..auth import require_roles
from ..case_access import STAFF_ROLES, can_access_case, get_case, require_case_access
from ..database import SessionLocal, get_db
from ..models import CollaborationEntry, Report, User
from ..schemas import (
    CollaborationEntryIn,
    CollaborationEntryOut,
    CollaborationEntryUpdate,
    CollaborationOut,
)

router = APIRouter(prefix="/api/reports", tags=["collaboration"])
ws_router = APIRouter(tags=["collaboration"])

NOTICE = (
    "Staff coordination only. Do not enter survivor narratives, contact details or "
    "third-party personal information. SafeReport does not notify anyone automatically."
)
KINDS = ("note", "task", "handover", "followup")
STATUSES = ("open", "in_progress", "done", "cancelled")
connections: dict[int, set[WebSocket]] = {}


def _ts(value) -> str:
    return value.isoformat() + "Z" if value is not None else ""


def _entry_out(entry: CollaborationEntry) -> CollaborationEntryOut:
    return CollaborationEntryOut(
        id=entry.id,
        report_id=entry.report_id,
        author_id=entry.author_id,
        kind=entry.kind,
        body=entry.body,
        status=entry.status,
        assigned_to=entry.assigned_to,
        due_at=entry.due_at,
        created_at=_ts(entry.created_at),
        updated_at=_ts(entry.updated_at),
    )


async def broadcast(report_id: int, event: dict) -> None:
    for socket in list(connections.get(report_id, set())):
        try:
            await socket.send_json(event)
        except Exception:
            connections.get(report_id, set()).discard(socket)


@router.get("/{report_id}/collaboration", response_model=CollaborationOut)
def list_collaboration(
    report_id: int,
    kind: str | None = Query(default=None, max_length=20),
    status: str | None = Query(default=None, max_length=20),
    staff: User = Depends(require_roles("admin", "case_handler", "viewer")),
    db: Session = Depends(get_db),
):
    report = get_case(db, report_id)
    require_case_access(staff, report, db)
    query = db.query(CollaborationEntry).filter(CollaborationEntry.report_id == report.id)
    if kind:
        query = query.filter(CollaborationEntry.kind == kind.strip().lower())
    if status:
        query = query.filter(CollaborationEntry.status == status.strip().lower())
    entries = query.order_by(CollaborationEntry.created_at.asc(), CollaborationEntry.id.asc()).all()
    audit(
        db,
        "collaboration_viewed",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=report.id,
        details={"case_id": report.case_id, "count": len(entries)},
    )
    return CollaborationOut(
        notice=NOTICE,
        count=len(entries),
        entries=[_entry_out(entry) for entry in entries],
    )


@router.post("/{report_id}/collaboration", response_model=CollaborationEntryOut)
async def add_collaboration(
    report_id: int,
    payload: CollaborationEntryIn,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    report = get_case(db, report_id)
    require_case_access(staff, report, db)
    kind = payload.kind.strip().lower()
    if kind not in KINDS:
        raise HTTPException(status_code=400, detail="kind must be note, task, handover or followup")
    if payload.assigned_to is not None:
        assignee = db.query(User).filter(User.id == payload.assigned_to).first()
        if not assignee:
            raise HTTPException(status_code=400, detail="assigned_to is not a known user")
    entry = CollaborationEntry(
        report_id=report.id,
        author_id=staff.id,
        kind=kind,
        body=payload.body.strip(),
        status="open",
        assigned_to=payload.assigned_to,
        due_at=(payload.due_at or "")[:50] or None,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    audit(
        db,
        "collaboration_entry_added",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=report.id,
        details={"case_id": report.case_id, "entry_id": entry.id, "kind": kind},
    )
    await broadcast(
        report.id,
        {
            "type": "collaboration.updated",
            "case_id": report.case_id,
            "entry_id": entry.id,
            "kind": kind,
            "status": entry.status,
        },
    )
    return _entry_out(entry)


@router.patch("/{report_id}/collaboration/{entry_id}", response_model=CollaborationEntryOut)
async def update_collaboration(
    report_id: int,
    entry_id: int,
    payload: CollaborationEntryUpdate,
    staff: User = Depends(require_roles("admin", "case_handler")),
    db: Session = Depends(get_db),
):
    report = get_case(db, report_id)
    require_case_access(staff, report, db)
    entry = (
        db.query(CollaborationEntry)
        .filter(CollaborationEntry.id == entry_id, CollaborationEntry.report_id == report.id)
        .first()
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Collaboration entry not found")
    if payload.status is not None:
        status = payload.status.strip().lower()
        if status not in STATUSES:
            raise HTTPException(status_code=400, detail="status is not supported")
        entry.status = status
    if payload.body is not None:
        entry.body = payload.body.strip()
    db.commit()
    db.refresh(entry)
    audit(
        db,
        "collaboration_entry_updated",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=report.id,
        details={"case_id": report.case_id, "entry_id": entry.id, "status": entry.status},
    )
    await broadcast(
        report.id,
        {
            "type": "collaboration.updated",
            "case_id": report.case_id,
            "entry_id": entry.id,
            "kind": entry.kind,
            "status": entry.status,
        },
    )
    return _entry_out(entry)


def _authenticate_socket(db: Session, token: object, report_id: int) -> User:
    if not isinstance(token, str) or not token:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        payload = jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"])
        user = db.query(User).filter(User.id == payload["uid"]).first()
        if not user or user.role not in STAFF_ROLES:
            raise ValueError("invalid user")
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    report = db.query(Report).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    if not can_access_case(user, report, db):
        raise HTTPException(status_code=403, detail="Forbidden: not assigned to this case")
    return user


@ws_router.websocket("/ws/reports/{report_id}/collaboration")
async def collaboration_stream(websocket: WebSocket, report_id: int):
    db = SessionLocal()
    await websocket.accept()
    try:
        try:
            first = await websocket.receive_json()
            if not isinstance(first, dict):
                raise ValueError("invalid auth frame")
            user = _authenticate_socket(db, first.get("token"), report_id)
        except (ValueError, json.JSONDecodeError, WebSocketDisconnect):
            await websocket.close(code=1008)
            return
        except HTTPException as exc:
            await websocket.close(code=1008 if exc.status_code == 401 else 1000)
            return
        connections.setdefault(report_id, set()).add(websocket)
        await websocket.send_json({"type": "ready", "case_id": report_id, "role": user.role})
        try:
            while True:
                message = await websocket.receive_text()
                if message.strip().lower() == "ping":
                    await websocket.send_json({"type": "pong"})
        except WebSocketDisconnect:
            pass
    finally:
        connections.get(report_id, set()).discard(websocket)
        db.close()

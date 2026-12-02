"""Admin-only, read-only Live Database Inspector for panel demonstrations."""
import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from ..audit import audit
from ..auth import require_roles
from ..config import is_production
from ..crypto import get_fernet
from ..database import engine, get_db
from ..models import (
    AuditLog,
    CaseEvent,
    CaseMessage,
    CaseNote,
    CaseTask,
    ConsentRecord,
    InfoRequest,
    Referral,
    Report,
    ReportField,
    ReportRevision,
    RiskAssessment,
    User,
)

router = APIRouter(prefix="/api/admin/db", tags=["admin-db-inspector"])

HIDDEN_COLUMNS = {
    "password_hash",
    "salt",
    "tracking_passphrase_hash",
    "tracking_salt",
}

ENCRYPTED_COLUMNS: dict[str, set[str]] = {
    "reports": {"contact", "loc_precise", "description"},
    "report_fields": {"value"},
    "report_revisions": {"old_values", "new_values"},
    "info_requests": {"message"},
    "case_notes": {"body"},
    "consent_records": {"note"},
    "referrals": {"notes"},
    "case_messages": {"body"},
}

WHITELIST_TABLES = [
    "reports",
    "risk_assessments",
    "report_fields",
    "users",
    "case_events",
    "case_tasks",
    "consent_records",
    "info_requests",
    "report_revisions",
    "case_notes",
    "referrals",
    "case_messages",
    "case_links",
    "eval_runs",
    "audit_logs",
]


def _preview_cipher(raw_val: object) -> str:
    s = str(raw_val or "")
    if not s:
        return ""
    return s[:40] + ("…" if len(s) > 40 else "")


def _decrypt_val(raw_val: object) -> str:
    s = str(raw_val or "")
    if not s:
        return ""
    if s.startswith("fernet:"):
        f = get_fernet()
        if f is None:
            return _preview_cipher(s)
        try:
            return f.decrypt(s[len("fernet:"):].encode("utf-8")).decode("utf-8")
        except Exception:
            return _preview_cipher(s)
    return s


@router.get("/tables", response_model=dict)
def list_tables(
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    insp = inspect(engine)
    existing = set(insp.get_table_names())
    out = []
    for tname in WHITELIST_TABLES:
        if tname not in existing:
            continue
        cnt = db.execute(text(f"SELECT COUNT(*) FROM {tname}")).scalar() or 0
        enc_set = ENCRYPTED_COLUMNS.get(tname, set())
        cols = [
            {
                "name": col["name"],
                "encrypted": col["name"] in enc_set,
                "hidden": col["name"] in HIDDEN_COLUMNS,
            }
            for col in insp.get_columns(tname)
        ]
        out.append({"name": tname, "row_count": int(cnt), "columns": cols})
    return {"tables": out, "is_production": is_production()}


@router.get("/table/{name}", response_model=dict)
def read_table(
    name: str,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    decrypt: bool = Query(False),
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    if name not in WHITELIST_TABLES:
        raise HTTPException(status_code=404, detail="Table not found")
    if decrypt and is_production():
        raise HTTPException(status_code=403, detail="Decrypt for demo is disabled in production")

    insp = inspect(engine)
    if not insp.has_table(name):
        raise HTTPException(status_code=404, detail="Table not found")

    col_names = [c["name"] for c in insp.get_columns(name)]
    enc_set = ENCRYPTED_COLUMNS.get(name, set())
    total = int(db.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar() or 0)
    order_col = "id" if "id" in col_names else col_names[0]
    rows_raw = db.execute(
        text(f"SELECT * FROM {name} ORDER BY {order_col} DESC LIMIT :lim OFFSET :off"),
        {"lim": limit, "off": offset},
    ).mappings().all()

    if decrypt:
        audit(
            db,
            "db_inspector_decrypt",
            actor_id=admin.id,
            actor_role=admin.role,
            details={"table": name, "limit": limit, "offset": offset},
        )

    rows = []
    for r in rows_raw:
        item = {}
        for col in col_names:
            val = r[col]
            if col in HIDDEN_COLUMNS:
                item[col] = "[hidden]"
            elif col in enc_set:
                item[col] = _decrypt_val(val) if decrypt else _preview_cipher(val)
            elif isinstance(val, datetime.datetime):
                item[col] = val.isoformat()
            else:
                item[col] = val
        rows.append(item)

    return {
        "table": name,
        "total": total,
        "limit": limit,
        "offset": offset,
        "decrypted": bool(decrypt),
        "columns": [
            {"name": c, "encrypted": c in enc_set, "hidden": c in HIDDEN_COLUMNS}
            for c in col_names
        ],
        "rows": rows,
    }


@router.get("/activity", response_model=dict)
def live_activity(
    since: Optional[str] = Query(None),
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    """Metadata-only live activity feed across core tables (never includes free text)."""
    since_dt = None
    if since:
        s = since.strip()
        if s.endswith("Z"):
            s = s[:-1]
        try:
            since_dt = datetime.datetime.fromisoformat(s)
        except ValueError:
            since_dt = None

    items: list[dict] = []

    def _keep(dt: Optional[datetime.datetime]) -> bool:
        if dt is None:
            return False
        if since_dt is not None and dt <= since_dt:
            return False
        return True

    for r in db.query(Report).order_by(Report.id.desc()).limit(10).all():
        if _keep(r.created_at):
            items.append({
                "time": r.created_at.isoformat(),
                "table": "reports",
                "operation": "INSERT",
                "row_id": r.id,
                "summary": f"case={r.case_id} status={r.status} type={r.reporter_type}",
            })

    for ra in db.query(RiskAssessment).order_by(RiskAssessment.id.desc()).limit(10).all():
        if _keep(ra.ai_generated_at):
            items.append({
                "time": ra.ai_generated_at.isoformat(),
                "table": "risk_assessments",
                "operation": "INSERT",
                "row_id": ra.id,
                "summary": f"report_id={ra.report_id} score={ra.risk_score} band={ra.risk_level} jev={ra.jev_source}",
            })

    for ev in db.query(CaseEvent).order_by(CaseEvent.id.desc()).limit(12).all():
        if _keep(ev.created_at):
            items.append({
                "time": ev.created_at.isoformat(),
                "table": "case_events",
                "operation": "INSERT",
                "row_id": ev.id,
                "summary": f"report_id={ev.report_id} event={ev.event_type}",
            })

    for n in db.query(CaseNote).order_by(CaseNote.id.desc()).limit(8).all():
        if _keep(n.created_at):
            items.append({
                "time": n.created_at.isoformat(),
                "table": "case_notes",
                "operation": "INSERT",
                "row_id": n.id,
                "summary": f"report_id={n.report_id} author_id={n.author_id} (encrypted)",
            })

    for m in db.query(CaseMessage).order_by(CaseMessage.id.desc()).limit(8).all():
        if _keep(m.created_at):
            items.append({
                "time": m.created_at.isoformat(),
                "table": "case_messages",
                "operation": "INSERT",
                "row_id": m.id,
                "summary": f"report_id={m.report_id} sender={m.sender} (encrypted)",
            })

    for ref in db.query(Referral).order_by(Referral.id.desc()).limit(8).all():
        if _keep(ref.created_at):
            items.append({
                "time": ref.created_at.isoformat(),
                "table": "referrals",
                "operation": "INSERT",
                "row_id": ref.id,
                "summary": f"report_id={ref.report_id} type={ref.type} status={ref.status}",
            })

    for a in db.query(AuditLog).order_by(AuditLog.id.desc()).limit(10).all():
        if _keep(a.timestamp):
            items.append({
                "time": a.timestamp.isoformat(),
                "table": "audit_logs",
                "operation": "INSERT",
                "row_id": a.id,
                "summary": f"action={a.action} role={a.actor_role or 'public'} report_id={a.report_id}",
            })

    items.sort(key=lambda x: x["time"], reverse=True)
    return {"items": items[:30]}

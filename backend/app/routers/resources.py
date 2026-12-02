"""Support resources (existing concept) + audit viewer (admin)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import AuditLog, User
from ..auth import require_roles
from ..audit import audit

router = APIRouter(tags=["resources"])

RESOURCES = [
    {"name": "Emergency (India)", "detail": "112 — National Emergency Response Support System (police, fire, medical), 24/7."},
    {"name": "Women Helpline (India)", "detail": "181 — 24/7 toll-free helpline for women in distress across India."},
    {"name": "Women Police Helpline (India)", "detail": "1091 — Direct police helpline for women."},
    {"name": "NCW Helpline (India)", "detail": "7827-170-170 / 011-26942369 — National Commission for Women (24/7 support)."},
    {"name": "Safety planning", "detail": "Keep copies of IDs/documents with a trusted person; plan a safe exit route."},
    {"name": "Digital safety", "detail": "Use a safe device or private browser; use Quick Exit and clear history if monitored."},
]


@router.get("/api/resources")
def resources():
    return RESOURCES


@router.get("/api/audit", response_model=list)
def list_audit(admin: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    rows = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(200).all()
    return [
        {"id": x.id, "actor_id": x.actor_id, "actor_role": x.actor_role, "action": x.action,
         "report_id": x.report_id, "details": x.details or {},
         "timestamp": x.timestamp.isoformat() if x.timestamp else ""}
        for x in rows
    ]

"""Safety-plan endpoints (Module 3). Admin/case_handler only.

Plans are case-scoped and never shared with viewers or external parties. An
ephemeral generation (`save=false`) returns a plan without storing it, so a
survivor-facing workflow can avoid persistence when requested.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..audit import audit
from ..auth import require_roles
from ..case_access import get_case, require_case_access
from ..database import get_db
from ..models import Report, SafetyPlan, User
from ..safety_plan import generate_plan

router = APIRouter(prefix="/api/reports", tags=["safety-plan"])
ROLES = ("admin", "case_handler")


class GenerateIn(BaseModel):
    answers: dict = {}
    save: bool = True


class UpdateIn(BaseModel):
    content: dict


def _out(row: SafetyPlan) -> dict:
    return {
        "id": str(row.id),
        "report_id": row.report_id,
        "content": row.content,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _report(db: Session, report_id: int, staff: User) -> Report:
    r = get_case(db, report_id)
    require_case_access(staff, r, db)
    return r


def _valid_content(content: dict) -> bool:
    return isinstance(content, dict) and isinstance(content.get("sections"), list)


@router.get("/{report_id}/safety-plan", response_model=dict)
def get_plan(
    report_id: int,
    staff: User = Depends(require_roles(*ROLES)),
    db: Session = Depends(get_db),
):
    _report(db, report_id, staff)
    row = db.query(SafetyPlan).filter(SafetyPlan.report_id == report_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="No safety plan for this case yet")
    return _out(row)


@router.post("/{report_id}/safety-plan", response_model=dict)
def generate(
    report_id: int,
    body: GenerateIn,
    staff: User = Depends(require_roles(*ROLES)),
    db: Session = Depends(get_db),
):
    report = _report(db, report_id, staff)
    content = generate_plan(body.answers, case_id=report.case_id)
    if not body.save:
        # Ephemeral: nothing is written to the database.
        audit(
            db, "safety_plan_generated", actor_id=staff.id, actor_role=staff.role,
            report_id=report.id, details={"ephemeral": True},
        )
        return {"id": None, "report_id": report.id, "content": content,
                "created_at": None, "updated_at": None, "ephemeral": True}

    row = db.query(SafetyPlan).filter(SafetyPlan.report_id == report.id).first()
    if row:
        row.content = content
        row.owner_id = staff.id
    else:
        row = SafetyPlan(report_id=report.id, owner_id=staff.id, content=content)
        db.add(row)
    db.commit()
    db.refresh(row)
    audit(
        db, "safety_plan_generated", actor_id=staff.id, actor_role=staff.role,
        report_id=report.id, details={"ephemeral": False},
    )
    return _out(row)


@router.put("/{report_id}/safety-plan", response_model=dict)
def update_plan(
    report_id: int,
    body: UpdateIn,
    staff: User = Depends(require_roles(*ROLES)),
    db: Session = Depends(get_db),
):
    if not _valid_content(body.content):
        raise HTTPException(status_code=400, detail="content must include a sections list")
    _report(db, report_id, staff)
    row = db.query(SafetyPlan).filter(SafetyPlan.report_id == report_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="No safety plan for this case yet")
    row.content = body.content
    row.owner_id = staff.id
    db.commit()
    db.refresh(row)
    audit(
        db, "safety_plan_updated", actor_id=staff.id, actor_role=staff.role,
        report_id=report_id, details={"sections": len(body.content.get("sections", []))},
    )
    return _out(row)


@router.delete("/{report_id}/safety-plan", response_model=dict)
def delete_plan(
    report_id: int,
    staff: User = Depends(require_roles(*ROLES)),
    db: Session = Depends(get_db),
):
    _report(db, report_id, staff)
    row = db.query(SafetyPlan).filter(SafetyPlan.report_id == report_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="No safety plan for this case yet")
    db.delete(row)
    db.commit()
    audit(
        db, "safety_plan_deleted", actor_id=staff.id, actor_role=staff.role,
        report_id=report_id, details={},
    )
    return {"ok": True}

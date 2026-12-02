"""NEW AI endpoints (additive only):
POST /api/reports/{id}/ai-analysis  - generate AI analysis (case_handler, admin)
GET  /api/reports/{id}/ai-analysis  - retrieve analysis (admin, case_handler, viewer)
POST /api/reports/{id}/override-risk - human override (case_handler, admin)
"""
import datetime
import hashlib
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import CaseTask, Report, RiskAssessment, User
from ..playbooks import get_playbook_tasks
from ..schemas import RiskAssessmentOut, OverrideIn
from ..auth import require_roles
from ..audit import audit
from ..ai.base import get_provider
from ..ai.fallback import fallback_analysis
from ..ai.redactor import redact_pii_with_counts
from ..ai.review_rules import evaluate_review_routing
from ..config import JEV_MIN_CONFIDENCE, jev_credentials
from ..lifecycle import compute_sla_due, final_band, record_event, require_case_owner_or_admin
from ..risk_engine import calculate_risk

router = APIRouter(prefix="/api/reports", tags=["ai-analysis"])
RULES_VERSION = "1.0.0"


def _to_out(a: RiskAssessment, case_id: str) -> dict:
    ti = a.threat_indicators or {}
    return {
        "report_id": a.report_id,
        "case_id": case_id,
        "risk_score": a.risk_score,
        "risk_level": a.risk_level,
        "abuse_types": a.abuse_types or [],
        "threat_detected": ti.get("threat_detected"),
        "weapon_mentioned": ti.get("weapon_mentioned"),
        "stalking_detected": ti.get("stalking_detected"),
        "immediate_danger": ti.get("immediate_danger"),
        "recurring_incident": ti.get("recurring_incident"),
        "key_indicators": ti.get("key_indicators", []),
        "ai_summary": a.ai_summary,
        "ai_available": bool(a.ai_available),
        "reasons": ti.get("reasons", []),
        "ai_generated_at": a.ai_generated_at.isoformat() if a.ai_generated_at else None,
        "jev_answers": a.jev_answers or {},
        "jev_model": a.jev_model,
        "jev_source": a.jev_source or ("unavailable" if not a.ai_available else "offline"),
        "jev_latency_ms": a.jev_latency_ms,
        "needs_review": bool(a.needs_review) if a.needs_review is not None else True,
        "review_reasons": a.review_reasons or [],
        "attention_flag": bool(a.attention_flag) if a.attention_flag is not None else False,
        "stale": bool(a.stale) if a.stale is not None else False,
        "input_sha256": a.input_sha256,
        "redaction_counts": a.redaction_counts or {},
        "rules_version": a.rules_version or RULES_VERSION,
        "thresholds": a.thresholds or {},
        "trace": a.trace or [],
        "pii_redacted": True,
        "human_override": a.human_override,
        "override_reason": a.override_reason,
        "override_by": a.override_by,
        "override_at": a.override_at.isoformat() if a.override_at else None,
    }


@router.post("/{report_id}/ai-analysis", response_model=dict)
def generate_analysis(report_id: int, staff: User = Depends(require_roles("admin", "case_handler")),
                      db: Session = Depends(get_db)):
    r = db.query(Report).filter(Report.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found")
    require_case_owner_or_admin(r, staff)

    # Analyze WITHOUT logging the narrative.
    ai_available = True
    provider = get_provider()
    provider_name = provider.__class__.__name__
    jev_meta: dict = {}
    jev_configured = bool(jev_credentials()[0])
    try:
        if provider_name == "JevProvider":
            ai = provider.analyze(r.description, reporter_type=r.reporter_type)
        else:
            ai = provider.analyze(r.description)
        jev_meta = dict(getattr(provider, "last_meta", {}) or {})
    except Exception:
        try:
            ai = fallback_analysis(r.description)
            jev_meta = {"jev_source": "offline", "jev_model": "local-rules", "jev_latency_ms": 0, "jev_answers": {}}
        except Exception:
            ai = None
        if ai is None:
            # AI unavailable: mark row, do not fail the case workflow.
            row = db.query(RiskAssessment).filter(RiskAssessment.report_id == r.id).first()
            if not row:
                row = RiskAssessment(
                    report_id=r.id,
                    risk_score=None,
                    risk_level="UNAVAILABLE",
                    ai_available=False,
                    ai_summary="AI analysis unavailable",
                    jev_source="unavailable",
                    needs_review=True,
                    review_reasons=["AI analysis unavailable"],
                    attention_flag=False,
                )
                db.add(row)
            else:
                row.ai_available = False
                row.risk_level = "UNAVAILABLE"
                row.jev_source = "unavailable"
                row.needs_review = True
                row.review_reasons = ["AI analysis unavailable"]
                row.attention_flag = False
            r.sla_due_at = compute_sla_due(r.created_at, final_band(row))
            db.commit()
            audit(db, "ai_analysis_unavailable", actor_id=staff.id, actor_role=staff.role,
                  report_id=r.id, details={"case_id": r.case_id})
            return _to_out(row, r.case_id)

    score, level, reasons = calculate_risk(ai)
    jev_source = jev_meta.get("jev_source") or "offline"
    jev_answers = jev_meta.get("jev_answers") or {}
    jev_model = jev_meta.get("jev_model") or ("local-rules" if jev_source == "offline" else None)
    jev_latency_ms = jev_meta.get("jev_latency_ms")
    needs_review, review_reasons, attention_flag = evaluate_review_routing(
        narrative=r.description,
        jev_source=jev_source,
        jev_answers=jev_answers,
        local_immediate_danger=ai.immediate_danger,
        local_weapon=ai.weapon_mentioned,
        risk_band=level,
        ai_available=ai_available,
        jev_configured=jev_configured,
        min_confidence=JEV_MIN_CONFIDENCE,
    )
    redacted_text, red_total, red_counts = redact_pii_with_counts(r.description or "")
    input_sha256 = jev_meta.get("input_sha256") or hashlib.sha256(redacted_text.encode("utf-8")).hexdigest()
    redaction_counts = jev_meta.get("redaction_counts") or red_counts
    thresholds = {
        "min_confidence": JEV_MIN_CONFIDENCE,
        "attention_danger_p": 0.6,
        "link_suggest_p": 0.7,
    }
    trace = [
        {
            "step": "local_extraction",
            "source": "local_rules",
            "detail": f"Extracted {len(ai.abuse_types)} abuse types, {len(ai.key_indicators)} indicators",
        },
        {
            "step": "redaction",
            "source": "local_rules",
            "detail": f"Redacted {red_total} PII tokens",
            "counts": redaction_counts,
        },
        {
            "step": "jev_questions",
            "source": jev_source,
            "model": jev_model,
            "latency_ms": jev_latency_ms,
            "detail": f"{len(jev_answers)} structured questions answered ({jev_source})",
        },
        {
            "step": "deterministic_score",
            "source": "risk_engine",
            "detail": f"Score {score}/100 ({level}) from {len(reasons)} reasons",
        },
        {
            "step": "review_rules",
            "source": "review_rules",
            "detail": f"needs_review={needs_review}, attention_flag={attention_flag} ({len(review_reasons)} reasons)",
        },
    ]
    row = db.query(RiskAssessment).filter(RiskAssessment.report_id == r.id).first()
    payload = {
        "risk_score": score,
        "risk_level": level,
        "abuse_types": ai.abuse_types,
        "threat_indicators": {
            "threat_detected": ai.threat_detected,
            "weapon_mentioned": ai.weapon_mentioned,
            "recurring_incident": ai.recurring_incident,
            "stalking_detected": ai.stalking_detected,
            "immediate_danger": ai.immediate_danger,
            "key_indicators": ai.key_indicators,
            "reasons": reasons,
        },
        "ai_summary": ai.summary,
        "ai_available": ai_available,
        "ai_generated_at": datetime.datetime.utcnow(),
        "jev_answers": jev_answers,
        "jev_model": jev_model,
        "jev_source": jev_source,
        "jev_latency_ms": jev_latency_ms,
        "needs_review": needs_review,
        "review_reasons": review_reasons,
        "attention_flag": attention_flag,
        "stale": False,
        "input_sha256": input_sha256,
        "redaction_counts": redaction_counts,
        "rules_version": RULES_VERSION,
        "thresholds": thresholds,
        "trace": trace,
    }
    if not row:
        row = RiskAssessment(report_id=r.id, **payload)
        db.add(row)
    else:
        for k, v in payload.items():
            setattr(row, k, v)
        # regenerating clears a prior human override? No - keep override history; reset it.
        row.human_override = None
        row.override_reason = None
        row.override_by = None
        row.override_at = None
    r.sla_due_at = compute_sla_due(r.created_at, final_band(row))
    db.commit()
    db.refresh(row)

    # Auto-create suggested playbook tasks on first analysis if none exist
    if db.query(CaseTask).filter(CaseTask.report_id == r.id).count() == 0:
        pwy_ans = (jev_answers.get("support_pathway") or {}) if isinstance(jev_answers, dict) else {}
        pathway = str(pwy_ans.get("answer") or "general")
        titles = get_playbook_tasks(pathway)
        for title in titles:
            db.add(CaseTask(report_id=r.id, title=title, status="todo", created_by=staff.id))
        db.commit()
        record_event(db, r.id, "tasks_suggested", actor_id=staff.id, meta={"pathway": pathway, "count": len(titles)})
        audit(db, "tasks_suggested", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
              details={"case_id": r.case_id, "pathway": pathway, "count": len(titles)})

    record_event(db, r.id, "analysis_generated", actor_id=staff.id,
                 meta={"risk_score": score, "risk_level": level, "jev_source": jev_source})
    try:
        from ..ai.extractor import persist_extracted_fields
        persist_extracted_fields(db, r, jev_answers=jev_answers if isinstance(jev_answers, dict) else None)
    except Exception:
        pass
    try:
        from ..ai.case_linker import suggest_case_links
        suggest_case_links(db, r)
    except Exception:
        pass
    audit(db, "ai_analysis_generated", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "risk_score": score, "risk_level": level,
                   "provider": provider_name, "jev_source": jev_source, "jev_model": jev_model,
                   "needs_review": needs_review, "attention_flag": attention_flag})
    return _to_out(row, r.case_id)


@router.get("/{report_id}/ai-analysis", response_model=dict)
def get_analysis(report_id: int, staff: User = Depends(require_roles("admin", "case_handler", "viewer")),
                 db: Session = Depends(get_db)):
    r = db.query(Report).filter(Report.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found")
    if staff.role == "case_handler":
        require_case_owner_or_admin(r, staff)
    row = db.query(RiskAssessment).filter(RiskAssessment.report_id == report_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="No AI analysis yet")
    audit(db, "ai_analysis_viewed", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id})
    return _to_out(row, r.case_id)


@router.post("/{report_id}/override-risk", response_model=dict)
def override_risk(report_id: int, body: OverrideIn,
                  staff: User = Depends(require_roles("admin", "case_handler")),
                  db: Session = Depends(get_db)):
    level = body.human_override.upper()
    if level not in ("LOW", "MEDIUM", "HIGH"):
        raise HTTPException(status_code=400, detail="human_override must be LOW, MEDIUM or HIGH")
    r = db.query(Report).filter(Report.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found")
    require_case_owner_or_admin(r, staff)
    row = db.query(RiskAssessment).filter(RiskAssessment.report_id == report_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="No AI analysis to override yet")
    row.human_override = level
    row.override_reason = body.reason.strip()
    row.override_by = staff.id
    row.override_at = datetime.datetime.utcnow()
    cur_trace = list(row.trace or [])
    cur_trace.append({
        "step": "human_override",
        "source": "staff",
        "detail": f"Human override set to {level}",
    })
    row.trace = cur_trace
    r.sla_due_at = compute_sla_due(r.created_at, final_band(row))
    db.commit()
    db.refresh(row)
    record_event(db, r.id, "override", actor_id=staff.id,
                 meta={"ai_level": row.risk_level, "human_override": level})
    audit(db, "risk_override", actor_id=staff.id, actor_role=staff.role, report_id=r.id,
          details={"case_id": r.case_id, "ai_score": row.risk_score, "ai_level": row.risk_level,
                   "human_override": level, "reason": body.reason.strip()})
    return _to_out(row, r.case_id)

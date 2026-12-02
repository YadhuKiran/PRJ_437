"""Linked-case suggestions using ONLY non-identifying structured fields."""
from __future__ import annotations

import datetime
import json
from typing import Optional
from sqlalchemy.orm import Session

from .jev_provider import _noul, _post_jev
from ..config import jev_credentials
from ..models import CaseLink, Report, ReportField, RiskAssessment

_LINK_QUESTION = {
    "same_perpetrator_likely": {
        "type": "noul",
        "instructions": "Based solely on non-identifying structured attributes, how likely is it that these two reports involve the same perpetrator or linked series?",
        "criteria": {
            "true": "Same city, same perpetrator relationship, overlapping weapon or recurring pattern, close dates",
            "false": "Unlikely to be linked",
        },
    }
}


def _structured_profile(db: Session, report: Report, ra: Optional[RiskAssessment]) -> dict:
    fields = db.query(ReportField).filter(ReportField.report_id == report.id).all()
    fmap = {f.field: f.value for f in fields if f.status != "rejected"}
    city = (report.loc_city or fmap.get("incident_city") or report.location or "").strip().lower()
    rel = (fmap.get("perpetrator_relationship") or "").strip().lower()
    if not rel and ra and isinstance(ra.jev_answers, dict):
        rel = str((ra.jev_answers.get("perpetrator_relationship") or {}).get("answer") or "").lower()
    if rel == "unknown":
        rel = ""
    weapon = (fmap.get("weapon_type") or "").strip().lower()
    recency = ""
    if ra and isinstance(ra.jev_answers, dict):
        recency = str((ra.jev_answers.get("incident_recency") or {}).get("answer") or "").lower()
    ti = (ra.threat_indicators or {}) if ra else {}
    return {
        "city": city,
        "relationship": rel,
        "weapon_type": weapon,
        "recency": recency,
        "recurring_incident": bool(ti.get("recurring_incident")),
        "weapon_mentioned": bool(ti.get("weapon_mentioned")),
        "stalking_detected": bool(ti.get("stalking_detected")),
        "created_at": report.created_at,
    }


def score_link_pair(a_prof: dict, b_prof: dict) -> tuple[float, str]:
    """Score pair likelihood using ONLY non-identifying structured fields."""
    date_gap_days = 0
    if a_prof.get("created_at") and b_prof.get("created_at"):
        date_gap_days = abs((a_prof["created_at"] - b_prof["created_at"]).days)

    state_obj = {
        "case_a": {
            "city": a_prof["city"],
            "relationship": a_prof["relationship"],
            "weapon_type": a_prof["weapon_type"],
            "recency": a_prof["recency"],
            "recurring_incident": a_prof["recurring_incident"],
            "stalking_detected": a_prof["stalking_detected"],
        },
        "case_b": {
            "city": b_prof["city"],
            "relationship": b_prof["relationship"],
            "weapon_type": b_prof["weapon_type"],
            "recency": b_prof["recency"],
            "recurring_incident": b_prof["recurring_incident"],
            "stalking_detected": b_prof["stalking_detected"],
        },
        "date_gap_days": date_gap_days,
    }

    key, _host = jev_credentials()
    if key:
        try:
            res = _post_jev(json.dumps(state_obj), _LINK_QUESTION, timeout=10)
            raw = res.get("answers", res) if isinstance(res, dict) else {}
            p = _noul(raw.get("same_perpetrator_likely", {}))
            return round(p, 3), "live"
        except Exception:
            pass

    # Deterministic offline heuristic
    prob = 0.45
    if a_prof["city"] and a_prof["city"] == b_prof["city"]:
        prob += 0.15
    if a_prof["relationship"] and a_prof["relationship"] == b_prof["relationship"]:
        prob += 0.15
    if a_prof["weapon_type"] and a_prof["weapon_type"] == b_prof["weapon_type"]:
        prob += 0.12
    if a_prof["recurring_incident"] or b_prof["recurring_incident"]:
        prob += 0.08
    if date_gap_days <= 30:
        prob += 0.05
    return round(min(0.95, prob), 3), "offline"


def suggest_case_links(db: Session, report: Report) -> list[CaseLink]:
    """Prefilter <=5 candidates (<=120d, same city + relationship, weapon overlap or recurring) and persist >=0.7 links."""
    ra_a = db.query(RiskAssessment).filter(RiskAssessment.report_id == report.id).first()
    prof_a = _structured_profile(db, report, ra_a)
    if not prof_a["city"] or not prof_a["relationship"]:
        return []

    cutoff = datetime.datetime.utcnow() - datetime.timedelta(days=120)
    others = (
        db.query(Report)
        .filter(Report.id != report.id, (Report.status != "closed") | (Report.created_at >= cutoff))
        .order_by(Report.id.desc())
        .limit(80)
        .all()
    )
    ra_map = {
        a.report_id: a
        for a in db.query(RiskAssessment).filter(RiskAssessment.report_id.in_([o.id for o in others])).all()
    } if others else {}

    candidates = []
    for o in others:
        prof_b = _structured_profile(db, o, ra_map.get(o.id))
        if prof_b["city"] != prof_a["city"] or prof_b["relationship"] != prof_a["relationship"]:
            continue
        weapon_overlap = bool(prof_a["weapon_type"] and prof_a["weapon_type"] == prof_b["weapon_type"])
        recurring = prof_a["recurring_incident"] or prof_b["recurring_incident"]
        if not (weapon_overlap or recurring):
            continue
        candidates.append((o, prof_b))
        if len(candidates) >= 5:
            break

    created: list[CaseLink] = []
    for o, prof_b in candidates:
        a_id, b_id = min(report.id, o.id), max(report.id, o.id)
        if db.query(CaseLink).filter(CaseLink.report_a == a_id, CaseLink.report_b == b_id).first():
            continue
        prob, src = score_link_pair(prof_a, prof_b)
        if prob >= 0.7:
            row = CaseLink(report_a=a_id, report_b=b_id, source=src, probability=prob, status="suggested")
            db.add(row)
            created.append(row)
    if created:
        db.commit()
    return created

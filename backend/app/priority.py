"""Explainable case priority scoring (0–100) — never alters risk_engine score or band."""
from __future__ import annotations

import datetime
from typing import Any, Optional

_URGENCY_WEIGHT = {
    "critical": 1.0,
    "high": 0.75,
    "moderate": 0.4,
    "low": 0.1,
}


def _parse_dt(val: Any) -> Optional[datetime.datetime]:
    if isinstance(val, datetime.datetime):
        return val.replace(tzinfo=None) if val.tzinfo else val
    if isinstance(val, str) and val.strip():
        s = val.strip()
        if s.endswith("Z"):
            s = s[:-1]
        try:
            dt = datetime.datetime.fromisoformat(s)
            return dt.replace(tzinfo=None) if dt.tzinfo else dt
        except ValueError:
            return None
    return None


def priority_score(case: dict[str, Any], now: Optional[datetime.datetime] = None) -> dict[str, Any]:
    """Pure function: compute explainable 0-100 priority score + component breakdown.

    Weights:
      - 40% final risk score (0-100)
      - 25% Jev urgency (critical=1, high=0.75, moderate=0.4, low=0.1; 0.4 when unavailable)
      - 20% SLA pressure (elapsed/total capped at 1; overdue=1; 0 if responded/closed)
      - 10% attention flags (attention_flag or message_attention or needs_review)
      -  5% reporter_updated
    """
    cur = now or datetime.datetime.utcnow()
    if cur.tzinfo:
        cur = cur.replace(tzinfo=None)

    # 1) Risk (40%)
    risk_num = case.get("risk_score")
    band = (case.get("final_level") or case.get("risk_level") or "").upper()
    if risk_num is None:
        risk_norm = {"HIGH": 0.8, "MEDIUM": 0.5, "LOW": 0.2}.get(band, 0.0)
    else:
        risk_norm = max(0.0, min(1.0, float(risk_num) / 100.0))
    c_risk = round(40.0 * risk_norm, 2)

    # 2) Jev urgency (25%)
    urg = str(case.get("jev_urgency") or "").lower()
    urg_norm = _URGENCY_WEIGHT.get(urg, 0.4)
    c_urg = round(25.0 * urg_norm, 2)

    # 3) SLA pressure (20%)
    status = str(case.get("status") or "").lower()
    responded = case.get("first_response_at") is not None
    is_overdue = bool(case.get("is_overdue"))
    sla_norm = 0.0
    if status != "closed" and not responded:
        if is_overdue:
            sla_norm = 1.0
        else:
            due_dt = _parse_dt(case.get("sla_due_at"))
            created_dt = _parse_dt(case.get("created_at"))
            if due_dt is not None:
                if cur >= due_dt:
                    sla_norm = 1.0
                elif created_dt is not None and due_dt > created_dt:
                    total_s = (due_dt - created_dt).total_seconds()
                    elapsed_s = max(0.0, (cur - created_dt).total_seconds())
                    sla_norm = min(1.0, elapsed_s / total_s)
    c_sla = round(20.0 * sla_norm, 2)

    # 4) Attention flags (10%)
    has_attn = bool(case.get("attention_flag") or case.get("message_attention") or case.get("needs_review"))
    c_attn = 10.0 if has_attn else 0.0

    # 5) Reporter updated (5%)
    rep_upd = bool(case.get("reporter_updated"))
    c_upd = 5.0 if rep_upd else 0.0

    total = round(min(100.0, c_risk + c_urg + c_sla + c_attn + c_upd), 1)
    components = [
        {
            "name": "risk",
            "weight": 40,
            "contribution": c_risk,
            "reason": f"Risk {band or 'unassessed'} ({int(risk_num) if risk_num is not None else '—'})",
        },
        {
            "name": "jev_urgency",
            "weight": 25,
            "contribution": c_urg,
            "reason": f"Urgency: {urg or 'unavailable'}",
        },
        {
            "name": "sla_pressure",
            "weight": 20,
            "contribution": c_sla,
            "reason": "SLA overdue" if sla_norm >= 1.0 else (f"SLA {int(round(sla_norm * 100))}% elapsed" if sla_norm > 0 else "SLA ok"),
        },
        {
            "name": "attention",
            "weight": 10,
            "contribution": c_attn,
            "reason": (
                "Urgent message" if case.get("message_attention")
                else "Attention flag" if case.get("attention_flag")
                else "Needs review" if case.get("needs_review")
                else "No attention flag"
            ),
        },
        {
            "name": "reporter_updated",
            "weight": 5,
            "contribution": c_upd,
            "reason": "Updated by reporter" if rep_upd else "No reporter update",
        },
    ]
    active = sorted([c for c in components if c["contribution"] > 0], key=lambda x: x["contribution"], reverse=True)
    top_reasons = [c["reason"] for c in active[:2]] or ["Standard intake"]
    return {
        "score": total,
        "components": components,
        "top_reasons": top_reasons,
    }

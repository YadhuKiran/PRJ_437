"""Admin-only in-app evaluation runner and Jev calibration view."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..ai.jev_provider import JevProvider
from ..ai.mock_provider import MockProvider
from ..ai.validator import validate_ai_output
from ..schemas import AIAnalysisResult
from ..audit import audit
from ..auth import require_roles
from ..config import jev_credentials
from ..database import get_db
from ..lifecycle import final_band
from ..models import EvalRun, RiskAssessment, User
from ..risk_engine import TECH_LABELS, calculate_risk

router = APIRouter(prefix="/api/admin", tags=["admin-evaluation"])

INDICATORS = ("death_threat", "weapon", "immediate", "recurring", "stalking", "tech")
LEVELS = ("LOW", "MEDIUM", "HIGH")
EVAL_DATASET_PATH = Path(__file__).resolve().parents[2] / "scripts" / "eval_dataset.json"


def _extract_indicators(ai) -> dict[str, bool]:
    indicators_lower = [k.lower() for k in ai.key_indicators]
    death_threat = bool(
        ai.threat_detected
        and any(kw in " ".join(indicators_lower) for kw in ("death threat", "kill", "threat"))
    )
    tech = any(a.lower() in TECH_LABELS for a in ai.abuse_types) or any(
        "monitor" in k or "phone" in k for k in indicators_lower
    )
    return {
        "death_threat": death_threat,
        "weapon": bool(ai.weapon_mentioned),
        "immediate": bool(ai.immediate_danger),
        "recurring": bool(ai.recurring_incident),
        "stalking": bool(ai.stalking_detected),
        "tech": tech,
    }


def _prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    r = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * p * r) / (p + r) if (p + r) > 0 else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f1, 4), "tp": tp, "fp": fp, "fn": fn}


def _run_eval_dataset(cases: list[dict], provider_mode: str) -> dict:
    provider = JevProvider() if provider_mode == "live" else MockProvider()
    offline_fallback = MockProvider()
    ind_counts = {k: {"tp": 0, "fp": 0, "fn": 0} for k in INDICATORS}
    confusion = {exp: {pred: 0 for pred in LEVELS} for exp in LEVELS}
    by_lang: dict[str, dict[str, int]] = defaultdict(lambda: {"correct": 0, "total": 0})
    by_cat: dict[str, dict[str, int]] = defaultdict(lambda: {"correct": 0, "total": 0})
    misclassified: list[dict] = []
    correct = 0
    high_total = 0
    high_tp = 0
    fallback_count = 0
    live_error = ""
    live_aborted = False

    for c in cases:
        cid = c["id"]
        lang = c["lang"]
        cat = c["category"]
        exp_lvl = c["expected_level"]
        exp_ind = c["expected_indicators"]
        narrative = c.get("description") or c.get("text") or ""

        if provider_mode == "live" and not live_aborted:
            try:
                raw = provider.analyze(narrative)
            except Exception as exc:
                fallback_count += 1
                if not live_error:
                    live_error = str(exc)[:200]
                if any(tok in live_error for tok in ("401", "402", "429", "insufficient_quota")):
                    live_aborted = True
                raw = offline_fallback.analyze(narrative)
        elif provider_mode == "live":
            fallback_count += 1
            raw = offline_fallback.analyze(narrative)
        else:
            raw = provider.analyze(narrative)

        ai = raw if isinstance(raw, AIAnalysisResult) else validate_ai_output(raw)
        score, pred_lvl, _ = calculate_risk(ai)
        pred_ind = _extract_indicators(ai)

        for k in INDICATORS:
            e, p = bool(exp_ind.get(k)), bool(pred_ind.get(k))
            if e and p:
                ind_counts[k]["tp"] += 1
            elif not e and p:
                ind_counts[k]["fp"] += 1
            elif e and not p:
                ind_counts[k]["fn"] += 1

        confusion[exp_lvl][pred_lvl] += 1
        by_lang[lang]["total"] += 1
        by_cat[cat]["total"] += 1
        if exp_lvl == "HIGH":
            high_total += 1
            if pred_lvl == "HIGH":
                high_tp += 1
        if pred_lvl == exp_lvl:
            correct += 1
            by_lang[lang]["correct"] += 1
            by_cat[cat]["correct"] += 1
        else:
            misclassified.append({
                "id": cid,
                "lang": lang,
                "category": cat,
                "expected": exp_lvl,
                "predicted": pred_lvl,
                "score": score,
            })

    n = len(cases)
    out = {
        "n": n,
        "level_accuracy": round(correct / n, 4) if n > 0 else 0.0,
        "high_recall": round(high_tp / high_total, 4) if high_total > 0 else 0.0,
        "per_indicator": {k: _prf(**v) for k, v in ind_counts.items()},
        "confusion_matrix": confusion,
        "by_language": {k: {**v, "accuracy": round(v["correct"] / v["total"], 4) if v["total"] else 0.0} for k, v in by_lang.items()},
        "by_category": {k: {**v, "accuracy": round(v["correct"] / v["total"], 4) if v["total"] else 0.0} for k, v in by_cat.items()},
        "misclassified": misclassified,
    }
    if fallback_count:
        out["fallback_count"] = fallback_count
        out["note"] = f"Live Jev fell back to offline rules on {fallback_count}/{n} cases ({live_error or 'unavailable'})."
    return out


@router.post("/evaluation/run", response_model=dict)
def run_evaluation(
    provider: str = Query("offline"),
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    mode = (provider or "offline").strip().lower()
    if mode not in ("offline", "live"):
        raise HTTPException(status_code=400, detail="provider must be offline or live")
    if mode == "live" and not jev_credentials()[0]:
        raise HTTPException(status_code=409, detail="Jev API key is not configured; cannot run live evaluation.")
    if not EVAL_DATASET_PATH.is_file():
        raise HTTPException(status_code=404, detail=f"Evaluation dataset not found at {EVAL_DATASET_PATH.name}")

    cases = json.loads(EVAL_DATASET_PATH.read_text(encoding="utf-8"))
    metrics = _run_eval_dataset(cases, mode)
    row = EvalRun(provider=mode, n=metrics["n"], metrics=metrics, ran_by=admin.id)
    db.add(row)
    db.commit()
    db.refresh(row)
    audit(
        db,
        "evaluation_run",
        actor_id=admin.id,
        actor_role=admin.role,
        details={"eval_run_id": row.id, "provider": mode, "n": row.n, "level_accuracy": metrics["level_accuracy"]},
    )
    return {
        "id": row.id,
        "provider": row.provider,
        "ran_at": row.ran_at.isoformat() if row.ran_at else "",
        "n": row.n,
        "metrics": row.metrics,
    }


@router.get("/evaluation/latest", response_model=dict)
def latest_evaluation(
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    row = db.query(EvalRun).order_by(EvalRun.id.desc()).first()
    if not row:
        return {"run": None}
    return {
        "run": {
            "id": row.id,
            "provider": row.provider,
            "ran_at": row.ran_at.isoformat() if row.ran_at else "",
            "n": row.n,
            "metrics": row.metrics,
        }
    }


@router.get("/calibration", response_model=dict)
def jev_calibration(
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    live_rows = db.query(RiskAssessment).filter(RiskAssessment.jev_source == "live").all()
    if len(live_rows) < 20:
        return {"insufficient_data": True, "live_count": len(live_rows), "bins": []}

    edges = [(0.0, 0.2, "0.0–0.2"), (0.2, 0.4, "0.2–0.4"), (0.4, 0.6, "0.4–0.6"), (0.6, 0.8, "0.6–0.8"), (0.8, 1.01, "0.8–1.0")]
    bins = []
    for lo, hi, label in edges:
        bucket = []
        for ra in live_rows:
            ans = ra.jev_answers or {}
            p = (ans.get("immediate_danger") or {}).get("answer")
            if isinstance(p, (int, float)) and lo <= float(p) < hi:
                bucket.append(ra)
        high_cnt = sum(1 for ra in bucket if final_band(ra) == "HIGH")
        bins.append({
            "bin": label,
            "count": len(bucket),
            "high_share": round((high_cnt / len(bucket)) * 100, 1) if bucket else 0.0,
        })
    return {"insufficient_data": False, "live_count": len(live_rows), "bins": bins}

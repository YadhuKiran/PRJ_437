"""Pure review-routing and attention-flag rules (never alter risk_engine score/band)."""
from typing import Any


def evaluate_review_routing(
    *,
    narrative: str,
    jev_source: str,
    jev_answers: dict[str, dict[str, Any]],
    local_immediate_danger: bool,
    local_weapon: bool,
    risk_band: str,
    ai_available: bool = True,
    jev_configured: bool = False,
    min_confidence: float = 0.6,
) -> tuple[bool, list[str], bool]:
    """Return (needs_review, review_reasons, attention_flag).

    Pure function: deterministic, unit-testable, never modifies score or band.
    Offline mode without a Jev key is normal demo mode and does NOT trigger needs_review.
    """
    reasons: list[str] = []

    if not ai_available or jev_source == "unavailable":
        reasons.append("AI analysis unavailable")
    elif jev_configured and jev_source != "live":
        reasons.append("Live Jev unavailable (fell back to local rules)")

    text = (narrative or "").strip()
    if len(text) < 30 or len(text.split()) < 6:
        reasons.append("Narrative very short or ambiguous")

    # Check confidence on choice/score questions
    for qid, ans in (jev_answers or {}).items():
        if not isinstance(ans, dict):
            continue
        conf = ans.get("confidence")
        if isinstance(conf, (int, float)) and float(conf) < min_confidence:
            reasons.append(f"Low confidence on {qid} ({float(conf):.2f} < {min_confidence:.2f})")

    # Disagreement between Jev and local extraction on immediate_danger or weapon
    imm_ans = (jev_answers or {}).get("immediate_danger", {})
    imm_val = imm_ans.get("answer") if isinstance(imm_ans, dict) else None
    if isinstance(imm_val, (int, float)):
        jev_imm = float(imm_val) >= 0.5
        if jev_imm != bool(local_immediate_danger):
            reasons.append("Jev and local rules disagree on immediate_danger")

    wpn_ans = (jev_answers or {}).get("weapon_access", {})
    wpn_val = wpn_ans.get("answer") if isinstance(wpn_ans, dict) else None
    if isinstance(wpn_val, (int, float)):
        jev_wpn = float(wpn_val) >= 0.5
        if jev_wpn != bool(local_weapon):
            reasons.append("Jev and local rules disagree on weapon_access")

    # Jev needs_review noul >= 0.6
    nr_ans = (jev_answers or {}).get("needs_review", {})
    nr_val = nr_ans.get("answer") if isinstance(nr_ans, dict) else None
    if isinstance(nr_val, (int, float)) and float(nr_val) >= 0.6:
        reasons.append(f"Jev flagged needs_review ({float(nr_val):.2f})")

    # Attention flag: high immediate danger or strangulation while band < HIGH
    strang_ans = (jev_answers or {}).get("strangulation_or_choking", {})
    strang_val = strang_ans.get("answer") if isinstance(strang_ans, dict) else None
    imm_p = float(imm_val) if isinstance(imm_val, (int, float)) else 0.0
    strang_p = float(strang_val) if isinstance(strang_val, (int, float)) else 0.0
    attention_flag = (risk_band != "HIGH") and (imm_p >= 0.7 or strang_p >= 0.6)

    needs_review = len(reasons) > 0
    return needs_review, reasons, attention_flag

"""Deterministic, explainable aggregate pattern analysis.

This module must never return narratives, contact details, case ids, report
identifiers or other direct disclosures. It uses structured fields only.
"""
from collections import Counter
from typing import Dict, List

from .models import Report, RiskAssessment

INDICATORS = (
    ("threat_detected", "Threat indicator present"),
    ("weapon_mentioned", "Weapon mentioned"),
    ("immediate_danger", "Immediate danger indicator present"),
    ("stalking_detected", "Stalking indicator present"),
    ("recurring_incident", "Recurring incident indicator present"),
)
NOTICE = (
    "Aggregated from structured assessments only. This view excludes narratives, "
    "contact details and case identifiers; it is decision support, not a safety decision."
)


def explainable_patterns(reports: List[Report], assessments: Dict[int, RiskAssessment]) -> dict:
    analyzed = 0
    levels = {"HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNAVAILABLE": 0}
    counts = Counter()
    for report in reports:
        assessment = assessments.get(report.id)
        if not assessment:
            continue
        analyzed += 1
        level = (assessment.risk_level or "UNAVAILABLE").upper()
        if level not in levels:
            level = "UNAVAILABLE"
        levels[level] += 1
        indicators = assessment.threat_indicators or {}
        for key, _ in INDICATORS:
            if bool(indicators.get(key)):
                counts[key] += 1
    indicators = []
    explanations = []
    for key, label in INDICATORS:
        count = counts.get(key, 0)
        percent = round((count / analyzed) * 100) if analyzed else 0
        indicators.append({"indicator": label, "count": count, "percent": percent})
        if analyzed:
            explanations.append(f"{label}: {count}/{analyzed} analyzed cases ({percent}%).")
    if not analyzed:
        explanations.append("No analyzed cases are available for aggregate review.")
    return {
        "notice": NOTICE,
        "source": "structured-assessments",
        "cases_analyzed": analyzed,
        "levels": levels,
        "indicators": indicators,
        "explanations": explanations,
    }

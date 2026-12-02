"""Static pathway-specific reporter support cards built from India resources (no generated text)."""
from __future__ import annotations

from .routers.resources import RESOURCES

PATHWAY_TITLES = {
    "emergency": "Immediate Safety & Emergency Support",
    "shelter": "Safe Shelter & Accommodation Support",
    "medical": "Medical Care & Support Services",
    "legal": "Legal & Police Support Information",
    "counselling": "Counselling & Emotional Support",
    "general": "Support & Safety Resources",
}

PATHWAY_NOTES = {
    "emergency": "If you are in immediate danger, please contact emergency services right away.",
    "shelter": "Confidential shelter and crisis support services are available through the helplines below.",
    "medical": "If you are injured, you can seek confidential medical care and call 112 for urgent help.",
    "legal": "You can ask about legal aid, protection orders, or filing a complaint on your own terms.",
    "counselling": "Free, confidential emotional support and safety planning are available 24/7.",
    "general": "You are not alone. These confidential helplines are available whenever you feel safe to reach out.",
}


def build_support_card(pathway: str) -> dict:
    key = (pathway or "general").strip().lower()
    if key not in PATHWAY_TITLES:
        key = "general"
    return {
        "pathway": key,
        "title": PATHWAY_TITLES[key],
        "note": PATHWAY_NOTES[key],
        "resources": RESOURCES[:4],
    }

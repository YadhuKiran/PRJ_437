"""Static next-steps task templates keyed by Jev support_pathway."""

PLAYBOOKS: dict[str, list[str]] = {
    "emergency": [
        "Check safe-contact preferences",
        "Make first contact via safe channel or message thread",
        "Safety-planning conversation",
        "Offer referral: Emergency shelter / crisis response",
        "Record reporter consent for any external sharing",
        "Schedule follow-up",
        "Close with outcome",
    ],
    "shelter": [
        "Check safe-contact preferences",
        "Make first contact via safe channel or message thread",
        "Safety-planning conversation",
        "Offer referral: Shelter / safe accommodation",
        "Record reporter consent for any external sharing",
        "Schedule follow-up",
        "Close with outcome",
    ],
    "medical": [
        "Check safe-contact preferences",
        "Make first contact via safe channel or message thread",
        "Offer referral: Medical care / documentation",
        "Safety-planning conversation",
        "Record reporter consent for any external sharing",
        "Schedule follow-up",
        "Close with outcome",
    ],
    "legal": [
        "Check safe-contact preferences",
        "Make first contact via safe channel or message thread",
        "Offer referral: Legal aid / protection order support",
        "Record reporter consent for any external sharing",
        "Schedule follow-up",
        "Close with outcome",
    ],
    "counselling": [
        "Check safe-contact preferences",
        "Make first contact via safe channel or message thread",
        "Offer referral: Trauma-informed counselling",
        "Safety-planning conversation",
        "Schedule follow-up",
        "Close with outcome",
    ],
    "general": [
        "Check safe-contact preferences",
        "Make first contact via safe channel or message thread",
        "Offer referral: General support & helpline resources",
        "Schedule follow-up",
        "Close with outcome",
    ],
}


def get_playbook_tasks(pathway: str | None) -> list[str]:
    key = (pathway or "").strip().lower()
    return list(PLAYBOOKS.get(key, PLAYBOOKS["general"]))

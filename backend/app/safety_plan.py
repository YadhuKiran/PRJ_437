"""Personalized safety-plan generator (Module 3).

Design constraints from the brief, enforced here:
  * Never pressure a survivor to leave; language is conditional and neutral.
  * Never invent organizations, phone numbers or service availability.
  * Only use facts the person supplied; unknown answers are simply skipped.
  * The output is an editable checklist for a human, not a decision or advice.

The generator is deterministic so the plan is reproducible and explainable.
Verified Indian emergency numbers (112, 181) are the only contacts added.
"""
from __future__ import annotations

import datetime
import uuid

VERSION = "safety-plan/1.0.0"

DISCLAIMER = (
    "This plan is a private planning aid, not legal advice or an emergency "
    "service. You are in control of every decision, including whether and when "
    "to use any step. If you are in immediate danger, call 112."
)


def _item(text: str) -> dict:
    return {"id": uuid.uuid4().hex[:12], "text": text, "done": False}


def _truthy(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "y", "on")
    return bool(value)


def generate_plan(answers: dict | None, case_id: str | None = None) -> dict:
    answers = answers if isinstance(answers, dict) else {}
    sections: list[dict] = []

    def add(sid: str, title: str, items: list[str]) -> None:
        if items:
            sections.append({"id": sid, "title": title, "items": [_item(t) for t in items]})

    danger = _truthy(answers.get("immediate_danger"))
    living = str(answers.get("living_situation") or "").strip().lower()
    trusted = str(answers.get("trusted_support") or "").strip()
    contact = str(answers.get("emergency_contact") or "").strip()
    has_safe_place = _truthy(answers.get("has_safe_place"))
    documents = _truthy(answers.get("documents"))
    children = _truthy(answers.get("children"))
    medical = _truthy(answers.get("medical_needs"))
    finances = _truthy(answers.get("financial_dependence"))
    communication = _truthy(answers.get("safe_communication"))

    if danger:
        add("immediate", "If you are in immediate danger", [
            "Call 112 (emergency services) or ask someone nearby to call for you.",
            "Move to a place you consider safer, if you can do so without increasing risk.",
            "If you cannot speak safely, use the emergency call and wait for the operator.",
        ])
    else:
        add("immediate", "Emergency readiness", [
            "Save 112 as an emergency contact on your phone.",
            "Think of one route out of your home that you can take quickly if needed.",
            "Decide on a code word with a trusted person that means 'call for help'.",
        ])

    contacts = [
        "Emergency: 112 (police, fire, ambulance).",
        "Women Helpline: 181 (toll-free support line in India).",
    ]
    if contact:
        contacts.append(f"Your chosen emergency contact: {contact}.")
    if trusted:
        contacts.append(f"Trusted person you named: {trusted}.")
    add("contacts", "Emergency contacts", contacts)

    add("documents", "Important documents", [
        items for items in [
            "Keep copies of ID, address proof, and any court or protection orders.",
            "Store copies somewhere you can reach without going back inside the home."
            if has_safe_place else
            "Store copies with someone you trust or in a place only you can access.",
            "If documents are with the other person, note which ones are missing.",
        ]
        if items
    ] if documents else [
        "Make a short list of the documents you would want if you had to leave.",
        "Ask a trusted person whether they can safely keep a copy for you.",
    ])

    if children:
        add("children", "Children", [
            "Note each child's school, medication and any routines they rely on.",
            "Decide who could safely collect or look after them in an emergency.",
            "Keep a small bag with essentials where you can reach it.",
        ])

    if medical:
        add("medical", "Medical needs", [
            "List any medication, allergies and ongoing treatment.",
            "Note the nearest clinic or hospital you can get to.",
            "Keep a copy of prescriptions in your document set.",
        ])

    if finances:
        add("money", "Financial independence", [
            "Find out who controls each account, card and income source.",
            "Put a small amount of money aside if it is safe to do so.",
            "Ask a trusted person or a support line about financial assistance options.",
        ])

    add("communication", "Safe communication", [
        "Agree on one safe way for a trusted person to reach you.",
        "Avoid sharing your location or plans on shared devices or accounts.",
    ] + ([
        "Check whether your phone or accounts are being monitored; use a device you trust if possible.",
    ] if communication else []))

    if living == "with_partner":
        add("home", "While you are at home", [
            "Keep your phone charged and within reach.",
            "Think about which room is easiest to leave from.",
        ])
    elif living in ("with_family", "with_others"):
        add("home", "At home with others", [
            "Identify one person in the home you can ask to help keep you safe.",
        ])

    add("support", "Trusted support", [
        "Write down one person and one support service you can contact.",
        "Ask them what they can help with before you need it.",
    ])

    return {
        "case_id": case_id,
        "version": VERSION,
        "generated_at": datetime.datetime.utcnow().isoformat() + "Z",
        "disclaimer": DISCLAIMER,
        "notes": "",
        "sections": sections,
    }

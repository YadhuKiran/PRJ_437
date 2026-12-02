"""Non-blocking triage for incoming reporter messages (live Jev -> offline -> unavailable)."""
from __future__ import annotations

import re
from typing import Any

from .jev_provider import _choice, _confidence, _noul, _post_jev
from .mock_provider import _NEG_PREFIX, _pos
from .redactor import redact_pii
from ..config import jev_credentials

TRIAGE_QUESTIONS = {
    "new_danger_mentioned": {
        "type": "noul",
        "instructions": "Does this reporter message describe new or escalating physical danger, weapons, or threats?",
        "criteria": {
            "true": "New threat, weapon, assault, locked in, or immediate fear",
            "false": "No new physical danger mentioned",
        },
    },
    "wants_to_stop_or_withdraw": {
        "type": "noul",
        "instructions": "Is the reporter asking to stop, cancel, or withdraw their report?",
        "criteria": {
            "true": "Asks to withdraw, close, cancel, or stop follow-up",
            "false": "Does not ask to withdraw",
        },
    },
    "message_urgency": {
        "type": "choice",
        "instructions": "How urgent is a staff response to this reporter message?",
        "criteria": {
            "routine": "General update or non-urgent question",
            "reply_soon": "Needs timely follow-up or clarification",
            "urgent_safety": "Immediate safety concern or new threat/danger",
        },
    },
}

_NEW_DANGER_RE = re.compile(
    r"\b(kill|weapon|knife|chaku|gun|bandook|hit|beat|maara|peeta|threat|dhamki|locked|trapped|bleeding|khoon|danger|khatra|outside my)\b",
    re.I,
)
_NEG_DANGER_RE = re.compile(
    _NEG_PREFIX + r"(?:kill|weapon|knife|chaku|gun|bandook|hit|beat|maara|peeta|threat|dhamki|danger|khatra)\b",
    re.I,
)
_WITHDRAW_RE = re.compile(
    r"\b(withdraw|cancel|stop|close my report|delete my report|wapas|band kar)\b",
    re.I,
)
_NEG_WITHDRAW_RE = re.compile(
    _NEG_PREFIX + r"(?:withdraw|cancel|stop|close|wapas)\b",
    re.I,
)


def _offline_triage(redacted: str) -> dict[str, Any]:
    danger = _pos(_NEW_DANGER_RE, _NEG_DANGER_RE, redacted)
    withdraw = _pos(_WITHDRAW_RE, _NEG_WITHDRAW_RE, redacted)
    danger_p = 0.85 if danger else 0.1
    withdraw_p = 0.8 if withdraw else 0.08
    if danger:
        urgency = "urgent_safety"
    elif withdraw or len(redacted.strip()) > 40:
        urgency = "reply_soon"
    else:
        urgency = "routine"
    return {
        "triage_urgency": urgency,
        "triage_source": "offline",
        "triage_confidence": 0.6,
        "triage_flags": {
            "new_danger_mentioned": danger_p,
            "wants_to_stop_or_withdraw": withdraw_p,
        },
    }


def triage_message(text: str) -> dict[str, Any]:
    """Triage a reporter message. Never raises; degrades live -> offline -> unavailable."""
    try:
        redacted, _ = redact_pii(text or "")
        key, _host = jev_credentials()
        if key:
            try:
                res = _post_jev(f"Reporter message:\n{redacted[:2000]}", TRIAGE_QUESTIONS, timeout=10)
                raw = res.get("answers", res) if isinstance(res, dict) else {}
                nd = _noul(raw.get("new_danger_mentioned", {}))
                ww = _noul(raw.get("wants_to_stop_or_withdraw", {}))
                urg = _choice(raw.get("message_urgency", {})) or "routine"
                if urg not in ("routine", "reply_soon", "urgent_safety"):
                    urg = "urgent_safety" if nd >= 0.6 else "routine"
                conf = _confidence(raw.get("message_urgency", {}))
                return {
                    "triage_urgency": urg,
                    "triage_source": "live",
                    "triage_confidence": conf,
                    "triage_flags": {
                        "new_danger_mentioned": round(nd, 3),
                        "wants_to_stop_or_withdraw": round(ww, 3),
                    },
                }
            except Exception:
                return _offline_triage(redacted)
        return _offline_triage(redacted)
    except Exception:
        return {
            "triage_urgency": "routine",
            "triage_source": "unavailable",
            "triage_confidence": None,
            "triage_flags": {},
        }

"""Jev decision-layer provider (TypeSafe System One) - REAL cloud integration.

Verified contract (POST {host}/v1/systemone):
  Headers: Authorization: Bearer <key>, Content-Type: application/json
  Body: {"model": "jev-latest", "state": "<redacted state>",
         "questions": {id: {"type": "choice"|"score"|"noul",
                            "instructions": str, "criteria": ...}}}

Architecture:
  narrative -> redact_pii() + local extraction (MockProvider) ->
  structured state -> two bounded Jev calls (12 questions total) ->
  full per-question results stored in `last_meta`.
  NEVER changes risk_engine.py numeric score or band.
"""
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any

from .base import BaseAIProvider
from .mock_provider import MockProvider
from .redactor import redact_pii_with_counts
from ..config import GROQ_CHAT_HOST, JEV_MODEL, groq_credentials, jev_credentials

QUESTIONS_BATCH_1 = {
    "immediate_danger": {
        "type": "noul",
        "instructions": "Does this report contain indicators of immediate danger to the reporter?",
        "criteria": {
            "true": "Explicit threat, weapon, trapped now, fear of imminent harm",
            "false": "No immediate danger described",
        },
    },
    "weapon_access": {
        "type": "noul",
        "instructions": "Does the perpetrator have access to or mention a weapon?",
        "criteria": {
            "true": "Gun, knife, blade, bat, petrol, or other weapon mentioned",
            "false": "No weapon mentioned",
        },
    },
    "strangulation_or_choking": {
        "type": "noul",
        "instructions": "Does the report describe strangulation, choking, or suffocation?",
        "criteria": {
            "true": "Strangled, choked, grabbed throat, or prevented from breathing",
            "false": "No strangulation or choking mentioned",
        },
    },
    "children_involved": {
        "type": "noul",
        "instructions": "Are children or minors mentioned as present, threatened, or affected?",
        "criteria": {
            "true": "Kids, children, baby, son, daughter, or minor affected or present",
            "false": "No children mentioned",
        },
    },
    "victim_self_harm_risk": {
        "type": "noul",
        "instructions": "Does the reporter express self-harm or suicidal ideation?",
        "criteria": {
            "true": "Mentions suicide, ending own life, or self-harm",
            "false": "No self-harm risk mentioned",
        },
    },
    "escalation_recent": {
        "type": "noul",
        "instructions": "Is there evidence of recent escalation in frequency or severity?",
        "criteria": {
            "true": "Getting worse, more frequent, recent severe incident",
            "false": "No recent escalation described",
        },
    },
}

QUESTIONS_BATCH_2 = {
    "coercive_control": {
        "type": "noul",
        "instructions": "Are there indicators of coercive control (isolation, monitoring, financial/movement control)?",
        "criteria": {
            "true": "Locks in/out, controls money, monitors phone/location, isolates from family/friends",
            "false": "No coercive control described",
        },
    },
    "needs_review": {
        "type": "noul",
        "instructions": "Should this case require human review before any automated routing?",
        "criteria": {
            "true": "Any risk, ambiguity, or safety implication - default to review",
            "false": "Purely informational with clearly no risk",
        },
    },
    "urgency": {
        "type": "choice",
        "instructions": "What level of urgency does this report indicate?",
        "criteria": {
            "low": "No urgency expressed, general information request",
            "moderate": "Concerning behaviour, needs follow-up but no immediate threat",
            "high": "Serious threat, violence, or fear expressed",
            "critical": "Imminent risk of severe harm, explicit death threat, weapon, or trapped right now",
        },
    },
    "support_pathway": {
        "type": "choice",
        "instructions": "Which support pathway is most relevant for this report?",
        "criteria": {
            "emergency": "Immediate danger, needs emergency assistance now",
            "shelter": "Needs safe accommodation, fleeing, locked in, followed home",
            "medical": "Injury or possible injury needing medical care",
            "legal": "Threats, stalking, harassment needing police/legal support",
            "counselling": "Emotional abuse, fear, needs counselling/support",
            "general": "General information or unclear need",
        },
    },
    "suggested_next_step": {
        "type": "choice",
        "instructions": "What safe next step should staff consider?",
        "criteria": {
            "contact_reporter_safely": "Safe contact possible to offer direct support",
            "share_resources_only": "Low urgency or anonymous; provide helpline/safety resources",
            "refer_specialist": "Medical, legal, or shelter specialist referral needed",
            "supervisor_review": "High risk, ambiguity, or complex safety concerns requiring senior review",
        },
    },
    "coercive_control_intensity": {
        "type": "score",
        "instructions": "Rate the intensity of coercive control described in the report.",
        "criteria": {
            "none": "No coercive control indicators",
            "mild": "Occasional jealousy or minor restriction",
            "moderate": "Repeated monitoring, financial control, or isolation",
            "severe": "Pervasive control, locking in/out, constant surveillance, or severe intimidation",
        },
    },
    "incident_recency": {
        "type": "choice",
        "instructions": "How recently did the main reported incident occur?",
        "criteria": {
            "today": "Occurred today or right now",
            "this_week": "Occurred yesterday or within the last 7 days",
            "this_month": "Occurred within the last 30 days",
            "older": "Occurred more than a month ago",
            "unknown": "Timeframe not stated in the report",
        },
    },
    "perpetrator_relationship": {
        "type": "choice",
        "instructions": "What is the relationship of the perpetrator to the affected person?",
        "criteria": {
            "partner": "Spouse, husband, wife, or intimate partner",
            "ex_partner": "Former spouse or former partner",
            "in_laws": "In-laws or spouse's family",
            "other_family": "Parent, sibling, or other family member",
            "other": "Non-family person (neighbour, colleague, stranger)",
            "unknown": "Relationship not stated",
        },
    },
}

_STRANGLE_RE = re.compile(r"\b(strangle|strangled|choke|choked|choking|throat|suffocat)\b", re.I)
_CHILD_RE = re.compile(r"\b(kid|kids|child|children|baby|son|daughter|minor|bacch[ae])\b", re.I)
_SELF_HARM_RE = re.compile(r"\b(suicide|suicidal|self[- ]harm|kill myself|end my own life|hurt myself)\b", re.I)
_ESCALATE_RE = re.compile(r"\b(worse|escalat|every day|keeps|daily|more often|badh raha)\b", re.I)
_CONTROL_RE = re.compile(
    r"\b(lock|locked|money|bank account|phone|monitoring|tracking|isolat|permission|controls)\b", re.I
)

_extractor = MockProvider()


def _build_state(redacted_text: str, reporter_type: str, base) -> str:
    indicators = ", ".join(base.key_indicators) if base.key_indicators else "none"
    abuse = ", ".join(base.abuse_types) if base.abuse_types else "none"
    return (
        f"Reporter type: {reporter_type}\n"
        f"Locally extracted abuse types: {abuse}\n"
        f"Locally extracted indicators: {indicators}\n"
        f"Flags: threat={base.threat_detected}, weapon={base.weapon_mentioned}, "
        f"recurring={base.recurring_incident}, stalking={base.stalking_detected}, "
        f"immediate_danger={base.immediate_danger}\n\n"
        f"Redacted narrative:\n{redacted_text[:3500]}"
    )


def _is_chat_completions_host(host: str) -> bool:
    h = (host or "").lower()
    return "opencode.ai" in h or "api.groq.com" in h or h.rstrip("/").endswith("/chat/completions")


def _groq_grounded_summary(redacted_text: str, answers: dict, fallback_summary: str) -> tuple[str, str]:
    """Best-effort 1-2 sentence staff summary using Groq, grounded in redacted text + Jev answers."""
    g_key, g_model = groq_credentials()
    if not g_key:
        return fallback_summary, "local-rules"
    compact_jev = {
        k: v.get("answer")
        for k, v in (answers or {}).items()
        if isinstance(v, dict) and v.get("answer") is not None
    }
    prompt = (
        "Write a concise, neutral 1-2 sentence caseworker summary of the redacted incident report below, "
        "incorporating the structured Jev triage signals (urgency, support_pathway, immediate_danger, etc.). "
        "Do NOT invent any names, dates, or facts not present in the redacted text or Jev signals, and do NOT mention 911. "
        "Return plain text only (no markdown, no bullet points).\n\n"
        f"Jev signals: {json.dumps(compact_jev)}\n\n"
        f"Redacted report:\n{(redacted_text or '')[:2500]}"
    )
    body = json.dumps({
        "model": g_model,
        "temperature": 0,
        "max_tokens": 450,
        "messages": [
            {"role": "system", "content": "You summarize redacted domestic violence intake reports for trained caseworkers."},
            {"role": "user", "content": prompt},
        ],
    }).encode()
    req = urllib.request.Request(
        GROQ_CHAT_HOST,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {g_key}",
            "User-Agent": "SafeReport/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode())
            text = ((((data.get("choices") or [{}])[0]).get("message") or {}).get("content") or "").strip()
            if len(text) >= 15:
                return text[:500], f"groq:{g_model}"
    except Exception:
        pass
    return fallback_summary, "local-rules"


def _build_chat_payload(model: str, state: str, questions: dict, host: str = "") -> bytes:
    """Adapt bounded Jev questions into an OpenAI-compatible JSON-mode request."""
    if "api.groq.com" in (host or "").lower():
        _, g_model = groq_credentials()
        effective_model = g_model if (not model or model == "jev-latest") else model
    else:
        effective_model = "deepseek-v4.1-flash-free" if (not model or model == "jev-latest") else model
    q_spec = {}
    for qid, q in questions.items():
        qtype = q.get("type", "noul")
        if qtype == "noul":
            q_spec[qid] = {"type": "noul", "return": {"noul": "float 0..1"}, "instructions": q.get("instructions", "")}
        elif qtype == "choice":
            q_spec[qid] = {
                "type": "choice",
                "options": list((q.get("choices") or {}).keys()),
                "return": {"choice": "one option key"},
                "instructions": q.get("instructions", ""),
            }
        else:
            q_spec[qid] = {"type": "score", "return": {"score": "number 0..10"}, "instructions": q.get("instructions", "")}
    prompt = (
        "Answer each bounded triage question from the redacted report state. "
        "Reply with ONLY a valid JSON object mapping each question id to its answer object.\n\n"
        f"Questions:\n{json.dumps(q_spec)}\n\nState:\n{(state or '')[:3500]}"
    )
    return json.dumps({
        "model": effective_model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": "You are a strict JSON triage classifier. Output JSON only."},
            {"role": "user", "content": prompt},
        ],
    }).encode()


def _parse_chat_response(raw: dict) -> dict:
    content = (((raw.get("choices") or [{}])[0]).get("message") or {}).get("content", "")
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.IGNORECASE)
    parsed = json.loads(cleaned)
    return parsed if isinstance(parsed, dict) else {}


def _format_systemone_questions(questions: dict) -> dict:
    """Ensure question shapes match jev-ai.org / SystemOne schema."""
    out = {}
    for qid, q in questions.items():
        qtype = q.get("type", "noul")
        if qtype == "noul":
            out[qid] = {"type": "noul", "instructions": q.get("instructions", "")}
        elif qtype == "score":
            crit = q.get("criteria")
            if isinstance(crit, dict):
                crit = list(crit.keys())
            out[qid] = {"type": "score", "instructions": q.get("instructions", ""), "criteria": crit or ["none", "mild", "moderate", "severe"]}
        else:
            out[qid] = q
    return out


def _post_jev(state: str, questions: dict, timeout: int = 25) -> dict:
    """Single round trip for a batch of questions."""
    key, host = jev_credentials()
    if not key:
        raise RuntimeError("Jev not configured (set JEV_API_KEY or JEV_AGENT_KEY)")
    is_chat = _is_chat_completions_host(host)
    model_name = os.getenv("JEV_MODEL", "") or JEV_MODEL
    if not is_chat and "jev-ai.org" in (host or "") and model_name not in ("jev-latest",):
        model_name = "jev-latest"
    body = (
        _build_chat_payload(model_name, state, questions, host)
        if is_chat
        else json.dumps({
            "model": model_name,
            "state": (state or "")[:4000],
            "questions": _format_systemone_questions(questions),
        }).encode()
    )
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key}",
        "User-Agent": "SafeReport/1.0",
    }
    if "openrouter" in (host or ""):
        headers["HTTP-Referer"] = "https://safereport.replit.app"
        headers["X-Title"] = "SafeReport DV triage demo"
    req = urllib.request.Request(host, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode())
            return _parse_chat_response(data) if is_chat else data
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode()[:500]
        except Exception:
            detail = ""
        g_key, g_model = groq_credentials()
        if g_key and not is_chat and e.code in (401, 402, 429):
            g_body = _build_chat_payload(g_model, state, questions, GROQ_CHAT_HOST)
            g_req = urllib.request.Request(
                GROQ_CHAT_HOST,
                data=g_body,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {g_key}",
                    "User-Agent": "SafeReport/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(g_req, timeout=timeout) as g_resp:
                return _parse_chat_response(json.loads(g_resp.read().decode()))
        if e.code == 401:
            raise RuntimeError(f"Jev auth failed (401 - wrong host/key pair). {detail}")
        if e.code == 429:
            raise RuntimeError(f"Jev quota exceeded (429). {detail}")
        raise RuntimeError(f"Jev request failed ({e.code}). {detail}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Jev unreachable ({e.reason})")


def _noul(ans: dict) -> float:
    if not isinstance(ans, dict):
        return 0.0
    for k in ("noul", "probability", "p", "value", "score"):
        v = ans.get(k)
        if isinstance(v, (int, float)):
            return max(0.0, min(1.0, float(v)))
    return 0.0


def _choice(ans: dict) -> str:
    if not isinstance(ans, dict):
        return ""
    for k in ("choice", "label", "key", "value", "winner", "legend"):
        v = ans.get(k)
        if isinstance(v, str):
            return v.lower()
    probs = ans.get("probabilities") or ans.get("probability") or {}
    if isinstance(probs, dict) and probs:
        try:
            return str(max(probs, key=lambda kk: probs[kk])).lower()
        except Exception:
            return ""
    return ""


def _confidence(ans: dict) -> float | None:
    if not isinstance(ans, dict):
        return None
    v = ans.get("confidence")
    return float(v) if isinstance(v, (int, float)) else None


def _normalize_answers(raw_answers: dict, questions: dict) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for qid, qdef in questions.items():
        ans = raw_answers.get(qid, {}) if isinstance(raw_answers, dict) else {}
        qtype = qdef["type"]
        probs = ans.get("probabilities") if isinstance(ans, dict) else None
        conf = _confidence(ans)
        if qtype == "noul":
            out[qid] = {
                "type": "noul",
                "answer": round(_noul(ans), 3),
                "probabilities": probs or {},
                "confidence": conf,
            }
        elif qtype == "score":
            val = _choice(ans) or str(ans.get("score", "none")).lower() if isinstance(ans, dict) else "none"
            out[qid] = {
                "type": "score",
                "answer": val,
                "probabilities": probs or {},
                "confidence": conf,
            }
        else:
            out[qid] = {
                "type": "choice",
                "answer": _choice(ans),
                "probabilities": probs or {},
                "confidence": conf,
            }
    return out


def _offline_estimates(text: str, base) -> dict[str, dict[str, Any]]:
    """Deterministic local-rules estimates for all 14 questions (source='offline')."""
    from .extractor import extract_fields

    t = text or ""
    strangle = bool(_STRANGLE_RE.search(t))
    children = bool(_CHILD_RE.search(t))
    self_harm = bool(_SELF_HARM_RE.search(t))
    escalate = bool(_ESCALATE_RE.search(t)) or bool(base.recurring_incident)
    control_hits = len(_CONTROL_RE.findall(t))
    coercive = control_hits > 0

    if re.search(r"\b(today|tonight|right now|this morning|aaj)\b", t, re.I):
        recency = "today"
    elif re.search(r"\b(yesterday|last night|kal|parso|this week|days ago)\b", t, re.I):
        recency = "this_week"
    elif re.search(r"\b(last month|weeks ago)\b", t, re.I):
        recency = "this_month"
    elif re.search(r"\b(last year|months ago|years ago)\b", t, re.I):
        recency = "older"
    else:
        recency = "unknown"

    rel = "unknown"
    for ef in extract_fields(t):
        if ef.field == "perpetrator_relationship":
            rel = ef.value
            break

    if base.immediate_danger or base.weapon_mentioned or strangle:
        urgency = "critical" if (base.weapon_mentioned or strangle) else "high"
    elif base.threat_detected or base.stalking_detected:
        urgency = "high" if base.recurring_incident else "moderate"
    else:
        urgency = "low"

    if urgency == "critical":
        pathway = "emergency"
        next_step = "supervisor_review"
    elif base.stalking_detected:
        pathway = "legal"
        next_step = "refer_specialist"
    elif base.immediate_danger:
        pathway = "shelter"
        next_step = "contact_reporter_safely"
    elif base.abuse_types:
        pathway = "counselling"
        next_step = "contact_reporter_safely"
    else:
        pathway = "general"
        next_step = "share_resources_only"

    if control_hits >= 3:
        cc_level = "severe"
    elif control_hits == 2:
        cc_level = "moderate"
    elif control_hits == 1:
        cc_level = "mild"
    else:
        cc_level = "none"

    needs_rev = 0.85 if (base.immediate_danger or base.threat_detected or strangle or len(t.strip()) < 30) else 0.35

    def _n(flag: bool, hi: float = 0.85, lo: float = 0.1) -> dict[str, Any]:
        return {"type": "noul", "answer": hi if flag else lo, "probabilities": {}, "confidence": None}

    return {
        "immediate_danger": _n(bool(base.immediate_danger or strangle)),
        "weapon_access": _n(bool(base.weapon_mentioned)),
        "strangulation_or_choking": _n(strangle, 0.8, 0.05),
        "children_involved": _n(children, 0.8, 0.05),
        "victim_self_harm_risk": _n(self_harm, 0.8, 0.05),
        "escalation_recent": _n(escalate, 0.75, 0.15),
        "coercive_control": _n(coercive, 0.75, 0.1),
        "needs_review": {"type": "noul", "answer": needs_rev, "probabilities": {}, "confidence": None},
        "urgency": {"type": "choice", "answer": urgency, "probabilities": {}, "confidence": 0.55},
        "support_pathway": {"type": "choice", "answer": pathway, "probabilities": {}, "confidence": 0.55},
        "suggested_next_step": {"type": "choice", "answer": next_step, "probabilities": {}, "confidence": 0.55},
        "coercive_control_intensity": {"type": "score", "answer": cc_level, "probabilities": {}, "confidence": 0.55},
        "incident_recency": {"type": "choice", "answer": recency, "probabilities": {}, "confidence": 0.55},
        "perpetrator_relationship": {"type": "choice", "answer": rel, "probabilities": {}, "confidence": 0.55},
    }


class JevProvider(BaseAIProvider):
    """Decision-support layer, NOT an autonomous decider.

    Returns base AIAnalysisResult (never alters risk_engine score/band) and
    populates `last_meta` with full per-question results, source, model, latency.
    """

    def __init__(self):
        self.last_meta: dict[str, Any] = {}

    def analyze(self, text: str, reporter_type: str = "victim", allow_live: bool = True):
        from .extractor import extract_fields

        # 1. Local extraction runs on raw text BEFORE redaction (contact fields stay local only).
        extracted = extract_fields(text or "")
        base = _extractor.analyze(text)  # validated AIAnalysisResult
        # 2. Redact PII BEFORE building state or sending anything to Jev.
        redacted_text, redaction_count, redaction_counts = redact_pii_with_counts(text or "")
        input_sha256 = hashlib.sha256(redacted_text.encode("utf-8")).hexdigest()
        key, _host = jev_credentials()
        if not key or not allow_live:
            answers = _offline_estimates(redacted_text, base)
            self.last_meta = {
                "provider": "jev-offline",
                "live": False,
                "jev_source": "offline",
                "jev_model": "local-rules",
                "jev_latency_ms": 0,
                "pii_redacted": True,
                "redaction_count": redaction_count,
                "redaction_counts": redaction_counts,
                "input_sha256": input_sha256,
                "extracted_fields_count": len(extracted),
                "jev_answers": answers,
            }
            return base

        state = _build_state(redacted_text, reporter_type, base)
        t0 = time.monotonic()
        p1 = _post_jev(state, QUESTIONS_BATCH_1)
        p2 = _post_jev(state, QUESTIONS_BATCH_2)
        latency_ms = int(round((time.monotonic() - t0) * 1000))

        raw1 = p1.get("answers", p1)
        raw2 = p2.get("answers", p2)
        answers = {
            **_normalize_answers(raw1, QUESTIONS_BATCH_1),
            **_normalize_answers(raw2, QUESTIONS_BATCH_2),
        }
        model_snapshot = p2.get("model") or p1.get("model") or JEV_MODEL
        summary_text, summary_source = _groq_grounded_summary(redacted_text, answers, base.summary)
        base = base.model_copy(update={"summary": summary_text})

        self.last_meta = {
            "provider": "jev-live",
            "live": True,
            "jev_source": "live",
            "jev_model": model_snapshot,
            "summary_source": summary_source,
            "jev_latency_ms": latency_ms,
            "pii_redacted": True,
            "redaction_count": redaction_count,
            "redaction_counts": redaction_counts,
            "input_sha256": input_sha256,
            "extracted_fields_count": len(extracted),
            "jev_answers": answers,
            "urgency": answers["urgency"]["answer"],
            "urgency_confidence": answers["urgency"]["confidence"],
            "support_pathway": answers["support_pathway"]["answer"],
            "pathway_confidence": answers["support_pathway"]["confidence"],
            "immediate_danger_p": answers["immediate_danger"]["answer"],
            "needs_review_p": answers["needs_review"]["answer"],
            "usage": p2.get("usage", p1.get("usage", {})),
        }
        return base


def verify_live(narrative: str, reporter_type: str = "victim") -> dict:
    """Live-key verification helper (used by /api/ai/verify). No DB writes."""
    from .review_rules import evaluate_review_routing
    from ..config import JEV_MIN_CONFIDENCE, jev_credentials
    from ..risk_engine import calculate_risk

    provider = JevProvider()
    try:
        ai = provider.analyze(narrative, reporter_type=reporter_type)
        meta = provider.last_meta
    except Exception as exc:
        # Graceful fallback to offline rules if live provider hits quota/network error
        offline = JevProvider()
        ai = offline.analyze(narrative, reporter_type=reporter_type, allow_live=False)
        meta = dict(offline.last_meta)
        meta["jev_error"] = str(exc)[:200]
    score, level, reasons = calculate_risk(ai)
    needs_review, review_reasons, attention_flag = evaluate_review_routing(
        narrative=narrative,
        jev_source=meta["jev_source"],
        jev_answers=meta["jev_answers"],
        local_immediate_danger=ai.immediate_danger,
        local_weapon=ai.weapon_mentioned,
        risk_band=level,
        ai_available=True,
        jev_configured=bool(jev_credentials()[0]),
        min_confidence=JEV_MIN_CONFIDENCE,
    )
    return {
        "score": score,
        "level": level,
        "reasons": reasons,
        "indicators": ai.key_indicators,
        "jev_answers": meta["jev_answers"],
        "jev_model": meta["jev_model"],
        "jev_source": meta["jev_source"],
        "jev_latency_ms": meta["jev_latency_ms"],
        "needs_review": needs_review,
        "review_reasons": review_reasons,
        "attention_flag": attention_flag,
        "pii_redacted": meta["pii_redacted"],
        "meta": meta,
    }

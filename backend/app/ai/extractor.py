"""Local deterministic structured field extractor (zero network calls).

Extracts proposed structured fields from raw narrative text BEFORE PII redaction.
Stores only field values (encrypted in DB) and character offsets (char_start, char_end) —
never raw narrative snippets.
"""
from __future__ import annotations

import datetime
import difflib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .mock_provider import _NEG_PREFIX

_DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "india_cities.json"


def _load_gazetteer() -> list[dict]:
    try:
        return json.loads(_DATA_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


GAZETTEER: list[dict] = _load_gazetteer()
_CITY_NAMES: dict[str, str] = {c["city"].lower(): c["city"] for c in GAZETTEER if c.get("city")}
_LOCALITY_TO_CITY: dict[str, tuple[str, str]] = {}
for _entry in GAZETTEER:
    _cname = _entry.get("city", "")
    for _loc in _entry.get("localities") or []:
        _LOCALITY_TO_CITY[_loc.lower()] = (_loc, _cname)


@dataclass
class ExtractedField:
    field: str
    value: str
    confidence: float
    source: str = "local_rules"
    char_start: Optional[int] = None
    char_end: Optional[int] = None


_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6,
    "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_DMY_DATE_RE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b")
_MONTH_DAY_RE = re.compile(
    r"\b(?:on\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+(\d{4}))?\b",
    re.I,
)
_DAYS_AGO_RE = re.compile(r"\b(\d{1,2})\s+days?\s+ago\b", re.I)
_REL_DATE_RULES: list[tuple[re.Pattern, int, float]] = [
    (re.compile(r"\b(day before yesterday|parso)\b", re.I), 2, 0.85),
    (re.compile(r"\b(yesterday|last night|kal)\b", re.I), 1, 0.85),
    (re.compile(r"\b(today|tonight|this morning|this evening|aaj)\b", re.I), 0, 0.85),
    (re.compile(r"\b(last week|pichle hafte)\b", re.I), 7, 0.70),
    (re.compile(r"\b(last month|pichle mahine)\b", re.I), 30, 0.60),
]

_ADDRESS_RE = re.compile(
    r"\b((?:house|flat|apt|apartment|room|plot|sector|block|phase|gali|lane|street|road|marg|nagar|colony|vihar|enclave)\s*(?:no\.?|number|#)?\s*[A-Za-z0-9/-]+(?:\s+[A-Za-z0-9/-]+){0,3}|near\s+[A-Z][A-Za-z0-9\s]{2,30})",
    re.I,
)

_WEAPON_RULES: list[tuple[str, re.Pattern, re.Pattern]] = [
    ("knife", re.compile(r"\b(knife|knives|chaku|blade|machete|dagger)\b", re.I), re.compile(_NEG_PREFIX + r"(?:knife|knives|chaku|blade|machete|dagger|weapon)\b", re.I)),
    ("gun", re.compile(r"\b(gun|pistol|rifle|revolver|bandook)\b", re.I), re.compile(_NEG_PREFIX + r"(?:gun|pistol|rifle|revolver|bandook|weapon)\b", re.I)),
    ("stick", re.compile(r"\b(stick|danda|rod|lathi|iron rod)\b", re.I), re.compile(_NEG_PREFIX + r"(?:stick|danda|rod|lathi|weapon)\b", re.I)),
    ("acid", re.compile(r"\b(acid|tezab)\b", re.I), re.compile(_NEG_PREFIX + r"(?:acid|tezab)\b", re.I)),
    ("rope", re.compile(r"\b(rope|rassi|wire)\b", re.I), re.compile(_NEG_PREFIX + r"(?:rope|rassi)\b", re.I)),
    ("bat", re.compile(r"\b(cricket bat|baseball bat|\bbat\b)\b", re.I), re.compile(_NEG_PREFIX + r"(?:cricket bat|baseball bat|bat)\b", re.I)),
    ("other", re.compile(r"\b(weapon|talwar|hammer|axe)\b", re.I), re.compile(_NEG_PREFIX + r"(?:weapon|talwar|hammer|axe)\b", re.I)),
]

_REL_RULES: list[tuple[str, re.Pattern, float]] = [
    ("ex_partner", re.compile(r"\b(ex[-\s]?husband|ex[-\s]?wife|ex[-\s]?partner|ex[-\s]?boyfriend|former partner)\b", re.I), 0.9),
    ("in_laws", re.compile(r"\b(in[-\s]?laws|mother[-\s]?in[-\s]?law|father[-\s]?in[-\s]?law|sister[-\s]?in[-\s]?law|brother[-\s]?in[-\s]?law|sasural|saas|sasur|nanad|devar|jeth)\b", re.I), 0.9),
    ("partner", re.compile(r"\b(husband|pati|wife|patni|partner|spouse|boyfriend|girlfriend|live[-\s]?in)\b", re.I), 0.9),
    ("other_family", re.compile(r"\b(father|papa|dad|mother|brother|bhai|uncle|chacha|mama|cousin|son|stepfather|family member)\b", re.I), 0.8),
    ("other", re.compile(r"\b(neighbour|neighbor|colleague|boss|landlord|stranger)\b", re.I), 0.7),
]

_CHILD_RE = re.compile(r"\b(kid|kids|child|children|baby|infant|son|daughter|minor|bacch[ae])\b", re.I)
_NEG_CHILD_RE = re.compile(_NEG_PREFIX + r"(?:kid|kids|child|children|baby|son|daughter|minor|bacch[ae])\b", re.I)

_INJURY_RE = re.compile(
    r"\b(bruis(?:e|ed|es|ing)|bleed(?:ing)?|blood|fracture[sd]?|burn(?:t|ed|s)?|cut|cuts|wound(?:s|ed)?|swelling|swollen|chot|khoon|injur(?:ed|y|ies))\b",
    re.I,
)
_NEG_INJURY_RE = re.compile(_NEG_PREFIX + r"(?:bruise|bleeding|blood|fracture|burn|cut|wound|swelling|chot|khoon|injury|injuries|hurt)\b", re.I)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+\d{1,3}[\s-]?)?(?:\(?\d{3,5}\)?[\s-]?)\d{3,5}[\s-]?\d{4,5}(?!\d)")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def nearest_city(lat: float, lon: float) -> Optional[dict]:
    best = None
    best_d = float("inf")
    for entry in GAZETTEER:
        d = haversine_km(lat, lon, float(entry["lat"]), float(entry["lon"]))
        if d < best_d:
            best_d = d
            best = entry
    return best


def _extract_date(text: str, ref_dt: datetime.datetime) -> Optional[ExtractedField]:
    ref_date = ref_dt.date()

    m = _ISO_DATE_RE.search(text)
    if m:
        try:
            d = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return ExtractedField("incident_date", d.isoformat(), 0.95, "local_rules", m.start(), m.end())
        except ValueError:
            pass

    m = _DMY_DATE_RE.search(text)
    if m:
        day, mon, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if yr < 100:
            yr += 2000
        try:
            d = datetime.date(yr, mon, day)
            return ExtractedField("incident_date", d.isoformat(), 0.9, "local_rules", m.start(), m.end())
        except ValueError:
            pass

    m = _MONTH_DAY_RE.search(text)
    if m:
        day = int(m.group(1))
        mon = _MONTHS[m.group(2).lower()]
        yr = int(m.group(3)) if m.group(3) else ref_date.year
        try:
            d = datetime.date(yr, mon, day)
            if not m.group(3) and d > ref_date:
                d = datetime.date(yr - 1, mon, day)
            return ExtractedField("incident_date", d.isoformat(), 0.9, "local_rules", m.start(), m.end())
        except ValueError:
            pass

    m = _DAYS_AGO_RE.search(text)
    if m:
        days = int(m.group(1))
        d = ref_date - datetime.timedelta(days=days)
        return ExtractedField("incident_date", d.isoformat(), 0.85, "local_rules", m.start(), m.end())

    for pat, delta, conf in _REL_DATE_RULES:
        m = pat.search(text)
        if m:
            d = ref_date - datetime.timedelta(days=delta)
            return ExtractedField("incident_date", d.isoformat(), conf, "local_rules", m.start(), m.end())
    return None


def _extract_city_and_locality(text: str) -> list[ExtractedField]:
    out: list[ExtractedField] = []
    lower = text.lower()
    matched_city: Optional[str] = None

    # 1. Exact locality match first
    for loc_low, (loc_name, city_name) in _LOCALITY_TO_CITY.items():
        m = re.search(rf"\b{re.escape(loc_low)}\b", lower)
        if m:
            out.append(ExtractedField("incident_locality", loc_name, 0.85, "local_rules", m.start(), m.end()))
            matched_city = city_name
            out.append(ExtractedField("incident_city", city_name, 0.8, "local_rules", m.start(), m.end()))
            break

    # 2. Exact city match
    if not matched_city:
        for cname_low, cname in _CITY_NAMES.items():
            m = re.search(rf"\b{re.escape(cname_low)}\b", lower)
            if m:
                matched_city = cname
                out.append(ExtractedField("incident_city", cname, 0.9, "local_rules", m.start(), m.end()))
                break

    # 3. Fuzzy city match for tokens >= 5 chars (e.g., Bengluru -> Bengaluru)
    if not matched_city:
        all_cities_low = list(_CITY_NAMES.keys())
        for m in re.finditer(r"\b[A-Za-z]{5,20}\b", text):
            tok = m.group(0).lower()
            hits = difflib.get_close_matches(tok, all_cities_low, n=1, cutoff=0.86)
            if hits:
                cname = _CITY_NAMES[hits[0]]
                out.append(ExtractedField("incident_city", cname, 0.72, "local_rules", m.start(), m.end()))
                break

    return out


def extract_fields(text: str, created_at: Optional[datetime.datetime] = None) -> list[ExtractedField]:
    """Deterministically extract structured fields from raw narrative text."""
    t = text or ""
    if not t.strip():
        return []
    ref_dt = created_at or datetime.datetime.now(datetime.timezone.utc)
    results: list[ExtractedField] = []

    dt_f = _extract_date(t, ref_dt)
    if dt_f:
        results.append(dt_f)

    results.extend(_extract_city_and_locality(t))

    m_addr = _ADDRESS_RE.search(t)
    if m_addr:
        results.append(ExtractedField("incident_address", m_addr.group(1).strip(), 0.7, "local_rules", m_addr.start(1), m_addr.end(1)))

    for w_type, pos_re, neg_re in _WEAPON_RULES:
        m = pos_re.search(t)
        if m and not neg_re.search(t):
            results.append(ExtractedField("weapon_type", w_type, 0.88, "local_rules", m.start(), m.end()))
            break

    for rel_key, pat, conf in _REL_RULES:
        m = pat.search(t)
        if m:
            results.append(ExtractedField("perpetrator_relationship", rel_key, conf, "local_rules", m.start(), m.end()))
            break

    m_child = _CHILD_RE.search(t)
    if m_child and not _NEG_CHILD_RE.search(t):
        results.append(ExtractedField("children_present", "yes", 0.85, "local_rules", m_child.start(), m_child.end()))

    inj_matches = list(_INJURY_RE.finditer(t))
    if inj_matches and not _NEG_INJURY_RE.search(t):
        terms = []
        for m in inj_matches:
            w = m.group(0).lower()
            if w not in terms:
                terms.append(w)
        results.append(
            ExtractedField(
                "injuries_mentioned",
                ", ".join(terms[:5]),
                0.82,
                "local_rules",
                inj_matches[0].start(),
                inj_matches[0].end(),
            )
        )

    m_phone = _PHONE_RE.search(t)
    if m_phone:
        results.append(ExtractedField("contact_phone", m_phone.group(0).strip(), 0.9, "local_rules", m_phone.start(), m_phone.end()))

    m_email = _EMAIL_RE.search(t)
    if m_email:
        results.append(ExtractedField("contact_email", m_email.group(0).strip(), 0.92, "local_rules", m_email.start(), m_email.end()))

    return results


def persist_extracted_fields(db, report, jev_answers: Optional[dict] = None) -> None:
    """Persist proposed local_rules fields without overwriting confirmed/edited/rejected rows."""
    from ..models import ReportField

    extracted = extract_fields(report.description or "", report.created_at)
    existing = db.query(ReportField).filter(ReportField.report_id == report.id).all()
    locked_fields = {rf.field for rf in existing if rf.status in ("confirmed", "edited", "rejected")}

    # Remove old proposed local_rules/jev rows for unlocked fields
    for rf in existing:
        if rf.status == "proposed" and rf.field not in locked_fields:
            db.delete(rf)

    seen_fields = set(locked_fields)
    now = datetime.datetime.utcnow()
    for item in extracted:
        if item.field in seen_fields:
            continue
        seen_fields.add(item.field)
        db.add(
            ReportField(
                report_id=report.id,
                field=item.field,
                value=item.value,
                confidence=item.confidence,
                source=item.source,
                status="proposed",
                char_start=item.char_start,
                char_end=item.char_end,
                created_at=now,
                updated_at=now,
            )
        )

    # Optional Jev perpetrator_relationship proposal if not already extracted locally
    if jev_answers and "perpetrator_relationship" not in seen_fields:
        rel_ans = jev_answers.get("perpetrator_relationship") or {}
        ans_val = str(rel_ans.get("answer") or "").lower()
        if ans_val and ans_val != "unknown":
            conf = rel_ans.get("confidence")
            db.add(
                ReportField(
                    report_id=report.id,
                    field="perpetrator_relationship",
                    value=ans_val,
                    confidence=float(conf) if isinstance(conf, (int, float)) else 0.55,
                    source="jev",
                    status="proposed",
                    char_start=None,
                    char_end=None,
                    created_at=now,
                    updated_at=now,
                )
            )
    db.commit()

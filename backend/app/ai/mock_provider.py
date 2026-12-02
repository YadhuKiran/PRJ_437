"""Mock provider: deterministic keyword analysis with negation & Hindi/Hinglish support.

Works fully offline. Never invents facts: only flags what the text evidences.
"""
import re
from .base import BaseAIProvider
from .validator import validate_ai_output

_NEG_PREFIX = r"(?:\b(?:never|no|not|didn't|did not|doesn't|does not|haven't|hasn't|without|neither)\b\s+(?:\w+\s+){0,2})"

WEAPON_RE = re.compile(r"\b(gun|knife|pistol|rifle|weapon|blade|bat|machete|chaku|bandook|talwar)\b", re.I)
NEG_WEAPON_RE = re.compile(_NEG_PREFIX + r"(?:gun|knife|pistol|rifle|weapon|blade|chaku|bandook)s?\b", re.I)

KILL_RE = re.compile(r"\b(kill|murder|dead|death threat|die|jaan se maar\w*|maar dal\w*|khatam kar\w*)\b", re.I)
NEG_KILL_RE = re.compile(_NEG_PREFIX + r"(?:kill|murder|death threat|jaan se maar\w*)\b", re.I)

THREAT_RE = re.compile(r"\b(threat|threaten|threatened|warned|told anyone|or else|dhamki|dhamkaya)\b", re.I)
NEG_THREAT_RE = re.compile(_NEG_PREFIX + r"(?:threat|threaten|threatened|dhamki)\b", re.I)

HIT_RE = re.compile(r"\b(hit|hits|hitting|beat|beating|slap|slapped|punch|punched|kick|kicked|assault|attack|maara|peeta|thappad)\b", re.I)
NEG_HIT_RE = re.compile(_NEG_PREFIX + r"(?:hit|beat|slap|punch|kick|assault|attack|maara|peeta)\b", re.I)

STALK_RE = re.compile(r"\b(follow|follows|following|stalk|watching me|waiting outside|waits outside|wait outside|outside my|shows up|peecha)\b", re.I)
NEG_STALK_RE = re.compile(_NEG_PREFIX + r"(?:follow|follows|following|stalk|stalking|peecha)\b", re.I)

PHONE_RE = re.compile(r"\b(phone|check.*phone|monitoring|tracking|spyware|messages|location|mobile check)\b", re.I)
FIN_RE = re.compile(r"\b(money|bank account|controls.*money|financial|allowance|debt|paise)\b", re.I)
REPEAT_RE = re.compile(r"\b(keeps|keep|again|every day|repeatedly|always|often|yesterday.*keeps|keeps.*check|roz|baar baar)\b", re.I)
DANGER_RE = re.compile(r"\b(kill|threat|afraid|fear|danger|hurt|harm|yesterday|dar|darr|khatra|chaku|dhamki)\b", re.I)


def _pos(pos_re: re.Pattern, neg_re: re.Pattern | None, text: str) -> bool:
    if not pos_re.search(text):
        return False
    if neg_re and neg_re.search(text):
        return False
    return True


class MockProvider(BaseAIProvider):
    def analyze(self, text: str):
        t = text or ""
        weapon = _pos(WEAPON_RE, NEG_WEAPON_RE, t)
        kill = _pos(KILL_RE, NEG_KILL_RE, t)
        threat = _pos(THREAT_RE, NEG_THREAT_RE, t) or kill
        hit = _pos(HIT_RE, NEG_HIT_RE, t)
        stalk = _pos(STALK_RE, NEG_STALK_RE, t)
        phone = bool(PHONE_RE.search(t))
        financial = bool(FIN_RE.search(t))
        repeat = bool(REPEAT_RE.search(t))
        danger = bool(DANGER_RE.search(t)) and (kill or hit or threat)

        abuse = []
        if hit:
            abuse.append("physical violence")
        if threat or kill:
            abuse.append("threat")
        if stalk:
            abuse.append("stalking")
        if phone:
            abuse.append("technology monitoring")
        if financial:
            abuse.append("financial abuse")

        indicators = []
        if kill:
            indicators.append("death threat")
        if hit:
            indicators.append("physical violence")
        if phone:
            indicators.append("phone monitoring")
        if stalk:
            indicators.append("stalking")
        if financial:
            indicators.append("financial control")
        if threat and not kill:
            indicators.append("threat")

        parts = []
        if hit:
            parts.append("physical violence")
        if kill:
            parts.append("an explicit threat of serious harm")
        elif threat:
            parts.append("a threat")
        if stalk:
            parts.append("stalking")
        if phone:
            parts.append("phone monitoring")
        summary = (
            "The report describes " + ", ".join(parts) + "." if parts else "not mentioned"
        )

        return validate_ai_output(
            {
                "abuse_types": abuse,
                "threat_detected": threat,
                "weapon_mentioned": weapon,
                "recurring_incident": repeat,
                "stalking_detected": stalk,
                "immediate_danger": danger,
                "key_indicators": indicators,
                "summary": summary,
            }
        )

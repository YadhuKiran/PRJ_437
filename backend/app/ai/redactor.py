"""PII redactor applied before any text leaves the backend to Jev."""
import re

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)
_AADHAAR_RE = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+\d{1,3}[\s-]?)?(?:\(?\d{3,5}\)?[\s-]?)\d{3,5}[\s-]?\d{4,5}(?!\d)"
)
_PIN_RE = re.compile(r"\b\d{6}\b")
_NAME_RE = re.compile(
    r"\b((?i:my name is|i am called|this is|name\s*:))\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b"
)


def redact_pii_with_counts(text: str) -> tuple[str, int, dict[str, int]]:
    """Redact PII and return (redacted_text, total_count, per_type_counts)."""
    if not text:
        return "", 0, {"email": 0, "url": 0, "id_number": 0, "phone": 0, "pin_code": 0, "name": 0}
    counts = {"email": 0, "url": 0, "id_number": 0, "phone": 0, "pin_code": 0, "name": 0}

    def _sub(key: str, pattern: re.Pattern, repl: str, s: str) -> str:
        s_new, n = pattern.subn(repl, s)
        counts[key] += n
        return s_new

    out = text
    out = _sub("email", _EMAIL_RE, "[EMAIL]", out)
    out = _sub("url", _URL_RE, "[URL]", out)
    out = _sub("id_number", _AADHAAR_RE, "[ID_NUMBER]", out)
    out = _sub("phone", _PHONE_RE, "[PHONE]", out)
    out = _sub("pin_code", _PIN_RE, "[PIN_CODE]", out)

    def _name_repl(m: re.Match) -> str:
        counts["name"] += 1
        return f"{m.group(1)} [NAME]"

    out = _NAME_RE.sub(_name_repl, out)
    return out, sum(counts.values()), counts


def redact_pii(text: str) -> tuple[str, int]:
    """Redact PII (emails, URLs, 12-digit IDs, phones, 6-digit PINs, names).

    Returns (redacted_text, replacement_count).
    """
    out, total, _ = redact_pii_with_counts(text)
    return out, total


def redact_text(text: str) -> str:
    redacted, _ = redact_pii(text)
    return redacted

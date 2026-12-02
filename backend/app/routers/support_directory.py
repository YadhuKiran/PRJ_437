import json

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .. import config
from ..audit import audit
from ..auth import require_roles
from ..case_access import get_case, require_case_access
from ..database import get_db
from ..models import User
from ..schemas import SupportDirectoryEntry, SupportDirectoryOut

router = APIRouter(prefix="/api/reports", tags=["support-directory"])

NOTICE = (
    "Vetted, deployment-approved referral information. SafeReport does not contact "
    "anyone, make appointments, or send case details. Check safety before using any "
    "contact detail from a shared or monitored device. Only vetted entries are shown."
)
MAX_ENTRIES = 100
MAX_TEXT = 500
SERVICES = {"housing", "legal", "counselling", "safety", "medical"}
# Entries without an "approved" key default to True for backwards compatibility.
DEFAULT_APPROVED = True


def _text(value: object, maximum: int = MAX_TEXT) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:maximum]


def _is_approved(item: dict) -> bool:
    """Return True when the entry is explicitly approved or has no approved key."""
    approved = item.get("approved")
    if approved is None:
        return DEFAULT_APPROVED
    return bool(approved)


def _load_entries() -> list[dict]:
    raw = _text(config.SUPPORT_DIRECTORY_JSON, 200_000)
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    entries: list[dict] = []
    for item in data[:MAX_ENTRIES]:
        if not isinstance(item, dict):
            continue
        if not _is_approved(item):
            continue
        services = item.get("services")
        if not isinstance(services, list):
            continue
        clean_services = [_text(value, 40).lower() for value in services if isinstance(value, str)]
        clean_services = [value for value in clean_services if value in SERVICES]
        entry = {
            "id": _text(item.get("id"), 80),
            "name": _text(item.get("name"), 120),
            "region": _text(item.get("region"), 80).lower(),
            "services": clean_services,
            "summary": _text(item.get("summary")),
            "contact_label": _text(item.get("contact_label"), 120),
            "contact_value": _text(item.get("contact_value"), 120),
            "availability": _text(item.get("availability"), 120),
            "approved": _is_approved(item),
        }
        if all(entry[key] for key in ("id", "name", "region", "summary", "contact_label", "contact_value")):
            entries.append(entry)
    return entries


@router.get("/{report_id}/support-directory", response_model=SupportDirectoryOut)
def support_directory(
    report_id: int,
    region: str | None = Query(default=None, max_length=80),
    service: str | None = Query(default=None, max_length=40),
    staff: User = Depends(require_roles("admin", "case_handler", "viewer")),
    db: Session = Depends(get_db),
):
    report = get_case(db, report_id)
    require_case_access(staff, report, db)
    entries = _load_entries()
    if region:
        wanted_region = region.strip().lower()
        entries = [entry for entry in entries if entry["region"] == wanted_region]
    if service:
        wanted_service = service.strip().lower()
        entries = [entry for entry in entries if wanted_service in entry["services"]]
    audit(
        db,
        "support_directory_viewed",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=report.id,
        details={"case_id": report.case_id, "count": len(entries)},
    )
    return SupportDirectoryOut(
        notice=NOTICE,
        source="deployment-configured",
        configured=bool(_load_entries()),
        count=len(entries),
        entries=[SupportDirectoryEntry(**entry) for entry in entries],
    )

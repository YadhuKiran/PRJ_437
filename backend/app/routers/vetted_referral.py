import json

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .. import config
from ..audit import audit
from ..auth import require_roles
from ..case_access import get_case, require_case_access
from ..database import get_db
from ..models import User
from ..schemas import (
    NgoPortalEntry,
    NgoPortalOut,
    NgoPortalQueryIn,
    LegalAidAppointmentEntry,
    LegalAidAppointmentOut,
    LegalAidAppointmentQueryIn,
)

router = APIRouter(prefix="/api/reports", tags=["vetted-referral"])

NOTICE = (
    "Deployment-configured referral information. SafeReport does not contact anyone, "
    "make appointments, or send case details. Check safety before using any contact "
    "detail from a shared or monitored device."
)
MAX_ENTRIES = 100
MAX_TEXT = 500


def _text(value: object, maximum: int = MAX_TEXT) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:maximum]


def _load_ngo_entries() -> list[dict]:
    raw = _text(config.NGO_PORTAL_JSON, 200_000)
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
        services = item.get("services")
        if not isinstance(services, list):
            continue
        clean_services = [_text(value, 40).lower() for value in services if isinstance(value, str)]
        entry = {
            "id": _text(item.get("id"), 80),
            "name": _text(item.get("name"), 120),
            "region": _text(item.get("region"), 80).lower(),
            "services": [v for v in clean_services if v in {"housing", "legal", "counselling", "safety", "medical"}],
            "summary": _text(item.get("summary")),
            "contact_label": _text(item.get("contact_label"), 120),
            "contact_value": _text(item.get("contact_value"), 120),
            "availability": _text(item.get("availability"), 120),
        }
        if all(entry[key] for key in ("id", "name", "region", "summary", "contact_label", "contact_value")):
            entries.append(entry)
    return entries


def _load_legal_aid_entries() -> list[dict]:
    raw = _text(config.LEGAL_AID_APPOINTMENTS_JSON, 200_000)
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
        entry = {
            "id": _text(item.get("id"), 80),
            "name": _text(item.get("name"), 120),
            "region": _text(item.get("region"), 80).lower(),
            "service": _text(item.get("service"), 40).lower(),
            "summary": _text(item.get("summary")),
            "contact_label": _text(item.get("contact_label"), 120),
            "contact_value": _text(item.get("contact_value"), 120),
            "availability": _text(item.get("availability"), 120),
            "appointment_label": _text(item.get("appointment_label"), 120),
        }
        if all(entry[key] for key in ("id", "name", "region", "summary", "contact_label", "contact_value", "appointment_label")):
            entries.append(entry)
    return entries


@router.get("/{report_id}/ ngo-portal", response_model=NgoPortalOut)
def ngo_portal(
    report_id: int,
    region: str | None = Query(default=None, max_length=80),
    service: str | None = Query(default=None, max_length=40),
    staff: User = Depends(require_roles("admin", "case_handler", "viewer")),
    db: Session = Depends(get_db),
):
    report = get_case(db, report_id)
    require_case_access(staff, report, db)
    entries = _load_ngo_entries()
    if region:
        wanted_region = region.strip().lower()
        entries = [entry for entry in entries if entry["region"] == wanted_region]
    if service:
        wanted_service = service.strip().lower()
        entries = [entry for entry in entries if wanted_service in entry["services"]]
    audit(
        db,
        " ngo_portal_viewed",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=report.id,
        details={"case_id": report.case_id, "count": len(entries)},
    )
    return NgoPortalOut(
        notice=NOTICE,
        source="deployment-configured",
        configured=bool(_load_ngo_entries()),
        count=len(entries),
        entries=[NgoPortalEntry(**entry) for entry in entries],
    )


@router.get("/{report_id}/ legal-aid-appointments", response_model=LegalAidAppointmentOut)
def legal_aid_appointments(
    report_id: int,
    region: str | None = Query(default=None, max_length=80),
    service: str | None = Query(default=None, max_length=40),
    staff: User = Depends(require_roles("admin", "case_handler", "viewer")),
    db: Session = Depends(get_db),
):
    report = get_case(db, report_id)
    require_case_access(staff, report, db)
    entries = _load_legal_aid_entries()
    if region:
        wanted_region = region.strip().lower()
        entries = [entry for entry in entries if entry["region"] == wanted_region]
    if service:
        wanted_service = service.strip().lower()
        entries = [entry for entry in entries if entry["service"] == wanted_service]
    audit(
        db,
        "legal_aid_appointment_viewed",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=report.id,
        details={"case_id": report.case_id, "count": len(entries)},
    )
    return LegalAidAppointmentOut(
        notice=NOTICE,
        source="deployment-configured",
        configured=bool(_load_legal_aid_entries()),
        count=len(entries),
        entries=[LegalAidAppointmentEntry(**entry) for entry in entries],
    )

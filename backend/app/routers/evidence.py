"""Encrypted evidence vault (Module 2) + irreversible image redaction (Module 11).

Access model (current phase): only `admin` and `case_handler` may touch
evidence. `viewer` is denied everywhere, matching the rule that survivor
disclosures and attachments are not readable by a read-only account.

Every sensitive action writes an EvidenceAccessLog row and an audit entry.
File bytes are never placed in the database, the audit trail, or a public URL.
"""
from __future__ import annotations

import datetime
import hashlib
import re
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..audit import audit
from ..auth import require_roles
from ..case_access import get_case, require_case_access
from .. import config
from ..database import get_db
from ..evidence_store import (
    EvidenceError,
    load,
    materialize,
    redact_document,
    save,
    scan_bytes,
    validate_upload,
    verify,
)
from ..models import (
    Evidence,
    EvidenceAccessLog,
    EvidenceIntegrityRecord,
    RedactionRecord,
    Report,
    User,
)
from ..ratelimit import enforce_rate_limit

router = APIRouter(prefix="/api", tags=["evidence"])

EVIDENCE_ROLES = ("admin", "case_handler")
CATEGORIES = {"image", "video", "audio", "pdf", "document", "other"}
_CHUNK = 64 * 1024
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def _redacted_name(original: str | None, mime: str) -> str:
    base = (original or "evidence").rsplit("/", 1)[-1]
    stem = base.rsplit(".", 1)[0] if "." in base else base
    stem = _SAFE_NAME.sub("_", stem)[:180] or "evidence"
    ext = "pdf" if mime == "application/pdf" else "png"
    return f"redacted-{stem}.{ext}"


class RedactIn(BaseModel):
    regions: list[dict] = []
    redact_pii: bool = False


def _ip_hash(request: Request) -> str:
    """Non-reversible client identifier for the access log (never raw IP)."""
    host = request.client.host if request.client else ""
    return hashlib.sha256(f"{host}:{config.JWT_SECRET}".encode()).hexdigest()[:32]


def _log(db: Session, evidence_id, staff: User, action: str, ip_hash: str) -> None:
    db.add(
        EvidenceAccessLog(
            evidence_id=evidence_id,
            actor_id=staff.id,
            actor_role=staff.role,
            action=action,
            ip_hash=ip_hash,
        )
    )


def _out(e: Evidence) -> dict:
    return {
        "id": str(e.id),
        "report_id": e.report_id,
        "category": e.category,
        "description": e.description or "",
        "incident_date": e.incident_date or "",
        "original_filename": e.original_filename,
        "mime_type": e.mime_type,
        "size_bytes": e.size_bytes,
        "sha256": e.sha256,
        "encryption": e.encryption,
        "is_redacted": bool(e.is_redacted),
        "parent_evidence_id": str(e.parent_evidence_id) if e.parent_evidence_id else None,
        "integrity_ok": e.integrity_ok,
        "integrity_verified_at": (
            e.integrity_verified_at.isoformat() if e.integrity_verified_at else None
        ),
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


def _get_evidence(db: Session, evidence_id: str) -> Evidence:
    try:
        uid = uuid.UUID(evidence_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=404, detail="Evidence not found")
    e = db.query(Evidence).filter(Evidence.id == uid, Evidence.deleted_at.is_(None)).first()
    if not e:
        raise HTTPException(status_code=404, detail="Evidence not found")
    return e


def _get_report(db: Session, report_id: int, staff: User) -> Report:
    r = get_case(db, report_id)
    require_case_access(staff, r, db)
    return r


def _require_evidence_access(staff: User, evidence: Evidence, db: Session) -> None:
    require_case_access(staff, get_case(db, evidence.report_id), db)


@router.post("/reports/{report_id}/evidence", response_model=dict)
def upload_evidence(
    report_id: int,
    request: Request,
    file: UploadFile = File(...),
    category: str = Form("other"),
    description: str = Form(""),
    incident_date: str = Form(""),
    staff: User = Depends(require_roles(*EVIDENCE_ROLES)),
    db: Session = Depends(get_db),
):
    enforce_rate_limit(
        request,
        scope="evidence_upload",
        limit=config.RATE_LIMIT_EVIDENCE,
        window_s=config.RATE_LIMIT_WINDOW_S,
        message="Too many evidence uploads. Please wait and try again.",
        extra_key=str(staff.id),
    )
    report = _get_report(db, report_id, staff)
    if category not in CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail="category must be one of: " + ", ".join(sorted(CATEGORIES)),
        )

    # Read in bounded chunks so an oversized upload is rejected early.
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = file.file.read(_CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > config.EVIDENCE_MAX_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds the {config.EVIDENCE_MAX_BYTES} byte limit",
            )
        chunks.append(chunk)
    data = b"".join(chunks)

    try:
        _ext, mime = validate_upload(file.filename or "", file.content_type or "", data)
        scan_bytes(data)
    except EvidenceError as exc:
        raise HTTPException(status_code=415, detail=str(exc))

    evidence_id = uuid.uuid4()
    try:
        storage_key, sha256 = save(evidence_id, data)
    except EvidenceError as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    ev = Evidence(
        id=evidence_id,
        report_id=report.id,
        category=category,
        description=(description or "").strip()[:2000] or None,
        incident_date=(incident_date or "").strip()[:50] or None,
        original_filename=(file.filename or "evidence")[:255],
        mime_type=mime,
        size_bytes=len(data),
        sha256=sha256,
        storage_key=storage_key,
        integrity_verified_at=datetime.datetime.utcnow(),
        integrity_ok=True,
        created_by=staff.id,
    )
    db.add(ev)
    db.add(
        EvidenceIntegrityRecord(
            evidence_id=evidence_id,
            sha256_recorded=sha256,
            sha256_observed=sha256,
            ok=True,
            checked_by=staff.id,
        )
    )
    _log(db, evidence_id, staff, "upload", _ip_hash(request))
    db.commit()
    db.refresh(ev)
    audit(
        db,
        "evidence_uploaded",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=report.id,
        details={"evidence_id": str(evidence_id), "mime": mime, "bytes": len(data)},
    )
    return _out(ev)


@router.get("/reports/{report_id}/evidence", response_model=dict)
def list_evidence(
    report_id: int,
    staff: User = Depends(require_roles(*EVIDENCE_ROLES)),
    db: Session = Depends(get_db),
):
    report = _get_report(db, report_id, staff)
    rows = (
        db.query(Evidence)
        .filter(Evidence.report_id == report.id, Evidence.deleted_at.is_(None))
        .order_by(Evidence.created_at.asc())
        .all()
    )
    return {"items": [_out(e) for e in rows]}


@router.get("/evidence/{evidence_id}", response_model=dict)
def evidence_metadata(
    evidence_id: str,
    request: Request,
    staff: User = Depends(require_roles(*EVIDENCE_ROLES)),
    db: Session = Depends(get_db),
):
    ev = _get_evidence(db, evidence_id)
    _require_evidence_access(staff, ev, db)
    _log(db, ev.id, staff, "view", _ip_hash(request))
    db.commit()
    return _out(ev)


def _cleanup(path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


@router.get("/evidence/{evidence_id}/download")
def download_evidence(
    evidence_id: str,
    request: Request,
    background: BackgroundTasks,
    staff: User = Depends(require_roles(*EVIDENCE_ROLES)),
    db: Session = Depends(get_db),
):
    ev = _get_evidence(db, evidence_id)
    _require_evidence_access(staff, ev, db)
    try:
        # Integrity is verified before any bytes are streamed.
        path = materialize(ev.id, ev.sha256)
    except EvidenceError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    _log(db, ev.id, staff, "download", _ip_hash(request))
    db.commit()
    audit(
        db,
        "evidence_downloaded",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=ev.report_id,
        details={"evidence_id": str(ev.id)},
    )
    safe = _SAFE_NAME.sub("_", ev.original_filename) or "evidence"

    def chunks():
        with open(path, "rb") as fh:
            while True:
                block = fh.read(64 * 1024)
                if not block:
                    break
                yield block

    background.add_task(_cleanup, path)
    return StreamingResponse(
        chunks(),
        media_type=ev.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe}"',
            "Content-Length": str(ev.size_bytes),
            "Cache-Control": "no-store",
        },
    )


@router.post("/evidence/{evidence_id}/verify", response_model=dict)
def verify_evidence(
    evidence_id: str,
    request: Request,
    staff: User = Depends(require_roles(*EVIDENCE_ROLES)),
    db: Session = Depends(get_db),
):
    ev = _get_evidence(db, evidence_id)
    _require_evidence_access(staff, ev, db)
    ok, observed = verify(ev.id, ev.sha256)
    ev.integrity_ok = ok
    ev.integrity_verified_at = datetime.datetime.utcnow()
    db.add(
        EvidenceIntegrityRecord(
            evidence_id=ev.id,
            sha256_recorded=ev.sha256,
            sha256_observed=observed or "",
            ok=ok,
            checked_by=staff.id,
        )
    )
    _log(db, ev.id, staff, "verify", _ip_hash(request))
    db.commit()
    audit(
        db,
        "evidence_verified",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=ev.report_id,
        details={"evidence_id": str(ev.id), "ok": ok},
    )
    return {"id": str(ev.id), "ok": ok, "sha256": ev.sha256, "observed_sha256": observed}


@router.get("/evidence/{evidence_id}/access-log", response_model=dict)
def access_log(
    evidence_id: str,
    staff: User = Depends(require_roles(*EVIDENCE_ROLES)),
    db: Session = Depends(get_db),
):
    ev = _get_evidence(db, evidence_id)
    _require_evidence_access(staff, ev, db)
    rows = (
        db.query(EvidenceAccessLog)
        .filter(EvidenceAccessLog.evidence_id == ev.id)
        .order_by(EvidenceAccessLog.at.desc())
        .all()
    )
    return {
        "items": [
            {
                "action": row.action,
                "actor_id": row.actor_id,
                "actor_role": row.actor_role,
                "at": row.at.isoformat() if row.at else None,
            }
            for row in rows
        ]
    }


@router.post("/evidence/{evidence_id}/redact", response_model=dict)
def redact_evidence(
    evidence_id: str,
    body: RedactIn,
    request: Request,
    staff: User = Depends(require_roles(*EVIDENCE_ROLES)),
    db: Session = Depends(get_db),
):
    """Create an irreversibly redacted COPY; the original is preserved."""
    original = _get_evidence(db, evidence_id)
    _require_evidence_access(staff, original, db)
    try:
        data = load(original.id, original.sha256)
        redacted, out_mime = redact_document(
            data, body.regions, body.redact_pii, original.mime_type
        )
        scan_bytes(redacted)
    except EvidenceError as exc:
        raise HTTPException(status_code=415, detail=str(exc))

    new_id = uuid.uuid4()
    try:
        storage_key, sha256 = save(new_id, redacted)
    except EvidenceError as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    copy = Evidence(
        id=new_id,
        report_id=original.report_id,
        category=original.category,
        description=(original.description or "") + " (redacted copy)",
        incident_date=original.incident_date,
        original_filename=_redacted_name(original.original_filename, out_mime),
        mime_type=out_mime,
        size_bytes=len(redacted),
        sha256=sha256,
        storage_key=storage_key,
        parent_evidence_id=original.id,
        is_redacted=True,
        integrity_verified_at=datetime.datetime.utcnow(),
        integrity_ok=True,
        created_by=staff.id,
    )
    db.add(copy)
    db.add(
        EvidenceIntegrityRecord(
            evidence_id=new_id,
            sha256_recorded=sha256,
            sha256_observed=sha256,
            ok=True,
            checked_by=staff.id,
        )
    )
    db.add(
        RedactionRecord(
            original_evidence_id=original.id,
            redacted_evidence_id=new_id,
            regions={"regions": body.regions, "redact_pii": body.redact_pii},
            created_by=staff.id,
        )
    )
    _log(db, original.id, staff, "redact", _ip_hash(request))
    db.commit()
    db.refresh(copy)
    audit(
        db,
        "evidence_redacted",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=original.report_id,
        details={
            "original_evidence_id": str(original.id),
            "redacted_evidence_id": str(new_id),
            "regions": len(body.regions),
            "redact_pii": body.redact_pii,
        },
    )
    return _out(copy)

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas import (
    LegalRightsCollection,
    LegalRightsGovernance,
    LegalRightsQueryIn,
    LegalRightsResponse,
    LegalRightsResult,
    LegalRightsTopic,
)
from ..auth import require_roles
from ..case_access import get_case, require_case_access
from ..audit import audit

router = APIRouter(prefix="/api/reports", tags=["legal-rights"])
governance_router = APIRouter(prefix="/api/legal-rights", tags=["legal-rights-governance"])

DISCLAIMER = (
    "General information only, not legal advice. Laws and options depend on location "
    "and circumstances. A qualified local adviser must confirm anything before it is "
    "relied on. SafeReport makes no contact and takes no action on your behalf."
)
CORPUS_VERSION = "2026-12-02-prototype"
DEFAULT_JURISDICTION = "generic"
REVIEW_STATUS = "prototype-unreviewed"
PRODUCTION_READY = False
REVIEW_NOTICE = (
    "Prototype corpus. Entries are non-jurisdictional and have not passed "
    "jurisdiction-specific legal review."
)

CORPUS = [
    {
        "id": "general-rights",
        "title": "General legal rights",
        "summary": "How to find reliable, jurisdiction-specific legal information.",
        "body": (
            "Legal rights and available options depend on where someone lives and on the "
            "specific circumstances. A qualified lawyer, accredited advocate or legal aid "
            "organisation in that jurisdiction can explain which protections may apply. "
            "This information is a prompt for that conversation, not a substitute for it."
        ),
        "source_label": "SafeReport static prototype: non-jurisdictional information",
        "source_url": "",
        "keywords": ["right", "rights", "legal", "law", "lawyer", "advocate", "legal aid", "court"],
    },
    {
        "id": "documents-records",
        "title": "Documents and records",
        "summary": "Keeping records only when it is safe to do so.",
        "body": (
            "If it is safe, useful records can include dates, short factual notes and copies "
            "of relevant documents stored somewhere the person who caused harm cannot access. "
            "Do not gather or move documents if doing so would increase risk. A trusted person "
            "or qualified adviser can help decide what is safe to keep."
        ),
        "source_label": "SafeReport static prototype: general safety-planning information",
        "source_url": "",
        "keywords": ["document", "documents", "record", "records", "evidence", "proof", "copy", "copies"],
    },
    {
        "id": "protective-options",
        "title": "Protective options and court processes",
        "summary": "What a local adviser can explain about orders and safety options.",
        "body": (
            "Eligibility, process and enforcement for protective orders or other court options "
            "vary by jurisdiction. A local legal aid organisation, court office or qualified "
            "lawyer can explain what is available and what is realistic in a specific situation. "
            "SafeReport does not file applications, contact authorities or make decisions."
        ),
        "source_label": "SafeReport static prototype: non-jurisdictional information",
        "source_url": "",
        "keywords": ["protective", "order", "orders", "court", "police", "authority", "authorities", "safety"],
    },
    {
        "id": "housing-work",
        "title": "Housing and workplace questions",
        "summary": "Rights in housing or employment require local, qualified advice.",
        "body": (
            "Housing, tenancy, workplace leave and related protections differ widely between "
            "jurisdictions and depend on the facts. A qualified local adviser can explain the "
            "options and limits. SafeReport does not assess eligibility or contact employers, "
            "landlords or services."
        ),
        "source_label": "SafeReport static prototype: non-jurisdictional information",
        "source_url": "",
        "keywords": ["housing", "tenancy", "landlord", "work", "workplace", "job", "employment", "leave"],
    },
    {
        "id": "digital-safety",
        "title": "Digital safety and privacy",
        "summary": "Reducing digital exposure from a safe device.",
        "body": (
            "Device and account settings can affect privacy and safety. If it is safe to do so, "
            "review passwords, location sharing and recovery options from a device that is not "
            "monitored. A local support service or digital-safety specialist can help without "
            "SafeReport contacting anyone."
        ),
        "source_label": "SafeReport static prototype: general digital-safety information",
        "source_url": "",
        "keywords": ["digital", "phone", "device", "password", "privacy", "location", "online", "account"],
    },
]

STOP_WORDS = {
    "about", "after", "again", "are", "can", "could", "does", "from", "have", "how",
    "into", "its", "legal", "many", "more", "most", "much", "my", "not", "now",
    "options", "please", "right", "rights", "should", "some", "that", "the", "their",
    "them", "then", "there", "these", "they", "this", "those", "what", "when", "where",
    "which", "who", "with", "would", "you", "your",
}


def _topic_fields(item: dict) -> dict:
    return {
        "id": item["id"],
        "title": item["title"],
        "summary": item["summary"],
        "source_label": item["source_label"],
        "source_url": item["source_url"],
        "jurisdiction": DEFAULT_JURISDICTION,
        "review_status": REVIEW_STATUS,
        "source_version": CORPUS_VERSION,
    }


def _topics() -> list[LegalRightsTopic]:
    return [LegalRightsTopic(**_topic_fields(item)) for item in CORPUS]


def _result(item: dict) -> LegalRightsResult:
    return LegalRightsResult(
        **_topic_fields(item),
        body=item["body"],
        source_status="static-prototype-not-legal-advice",
    )


def _retrieve(query: str, topic_ids: list[str]) -> list[dict]:
    selected = [item for item in CORPUS if not topic_ids or item["id"] in topic_ids]
    tokens = [word for word in query.lower().split() if len(word) >= 3 and word not in STOP_WORDS]
    if not tokens:
        return selected[:2]
    scored = []
    for item in selected:
        haystack = " ".join([item["title"], item["summary"], item["body"], *item["keywords"]]).lower()
        score = sum(1 for token in tokens if token in haystack)
        if score:
            scored.append((score, item))
    if not scored:
        return []
    scored.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
    return [item for _, item in scored[:3]]


@router.get("/{report_id}/legal-rights/topics", response_model=LegalRightsCollection)
def legal_rights_topics(
    report_id: int,
    staff: User = Depends(require_roles("admin", "case_handler", "viewer")),
    db: Session = Depends(get_db),
):
    report = get_case(db, report_id)
    require_case_access(staff, report, db)
    audit(
        db,
        "legal_rights_topics_viewed",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=report.id,
        details={"case_id": report.case_id, "count": len(CORPUS)},
    )
    return LegalRightsCollection(
        disclaimer=DISCLAIMER,
        retrieval_mode="static-local-only",
        production_ready=PRODUCTION_READY,
        items=_topics(),
    )


@router.post("/{report_id}/legal-rights/retrieve", response_model=LegalRightsResponse)
def legal_rights_retrieve(
    report_id: int,
    body: LegalRightsQueryIn,
    staff: User = Depends(require_roles("admin", "case_handler", "viewer")),
    db: Session = Depends(get_db),
):
    if not body.confirm_understood:
        raise HTTPException(status_code=400, detail="Explicit confirmation is required")
    report = get_case(db, report_id)
    require_case_access(staff, report, db)
    items = _retrieve(body.query.strip(), [value for value in body.topic_ids if value in {x["id"] for x in CORPUS}])
    audit(
        db,
        "legal_rights_retrieved",
        actor_id=staff.id,
        actor_role=staff.role,
        report_id=report.id,
        details={"case_id": report.case_id, "count": len(items), "confirmed": True},
    )
    return LegalRightsResponse(
        disclaimer=DISCLAIMER,
        retrieval_mode="static-local-only",
        production_ready=PRODUCTION_READY,
        confirmed=True,
        count=len(items),
        items=[_result(item) for item in items],
    )


@governance_router.get("/governance", response_model=LegalRightsGovernance)
def legal_rights_governance(
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    audit(
        db,
        "legal_rights_governance_viewed",
        actor_id=admin.id,
        actor_role=admin.role,
        details={"source_version": CORPUS_VERSION, "count": len(CORPUS)},
    )
    return LegalRightsGovernance(
        source_version=CORPUS_VERSION,
        default_jurisdiction=DEFAULT_JURISDICTION,
        production_ready=PRODUCTION_READY,
        review_required=True,
        notice=REVIEW_NOTICE,
        items=_topics(),
    )

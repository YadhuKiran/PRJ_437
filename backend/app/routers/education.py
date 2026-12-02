import json
from typing import List

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from .. import config
from ..auth import require_roles
from ..database import get_db
from ..models import User
from ..schemas import EducationResource, EducationResourcesOut, EducationResourcesQueryIn

router = APIRouter(prefix="/api/education", tags=["education"])

NOTICE = "Educational resources provided for staff training only; no survivor narratives."

# In-memory store (process‑level; data is not persisted across restarts).
_education_store: list[EducationResource] = []


def _education_store_add(resource: EducationResource) -> None:
    _education_store.append(resource)


@router.get("", response_model=EducationResourcesOut)
def list_education_resources(
    category: str | None = Query(default=None, max_length=80),
    staff: User = Depends(require_roles("admin", "case_handler", "viewer")),
    db: Session = Depends(get_db),
):
    resources = _education_store
    if category:
        resources = [r for r in resources if r.category.lower().startswith(category.lower())]
    return EducationResourcesOut(resources=resources)


@router.post("", response_model=EducationResource, dependencies=[Depends(require_roles("admin"))])
def add_education_resource(
    resource: EducationResource,
    staff: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    _education_store_add(resource)
    return resource

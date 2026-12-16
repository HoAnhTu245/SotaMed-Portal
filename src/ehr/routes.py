"""Doctor Portal EHR clinical read endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from src.auth.deps import require_doctor, require_patient_access
from src.auth.models import User
from src.db import get_db
from src.ehr import service
from src.ehr.schemas import (
    DocumentLink,
    PatientDetail,
    PatientListItem,
    PatientSummaryOut,
    ResourceDetail,
    ResourceOut,
)

router = APIRouter(prefix="/api/v1", tags=["patients"])


@router.get("/patients", response_model=list[PatientListItem])
def list_patients(
    doctor: Annotated[User, Depends(require_doctor)],
    db: Annotated[Session, Depends(get_db)],
) -> list[PatientListItem]:
    """List patients accessible to the authenticated doctor."""
    return service.list_accessible_patients(db, doctor=doctor)


@router.get("/patients/{patient_id}", response_model=PatientDetail)
def get_patient_detail(
    patient_id: str,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
) -> PatientDetail:
    """Return clinical overview, resource counts, and encounters for a patient."""
    return service.get_patient_detail(db, doctor=doctor, patient_id=patient_id)


@router.get("/patients/{patient_id}/resources", response_model=list[ResourceOut])
def list_patient_resources(
    patient_id: str,
    _doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
    resource_type: Annotated[str | None, Query(alias="type")] = None,
    encounter_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ResourceOut]:
    """List latest FHIR resource versions for a patient."""
    return service.list_patient_resources(
        db,
        patient_id=patient_id,
        resource_type=resource_type,
        encounter_id=encounter_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/patients/{patient_id}/resources/{resource_type}/{resource_id}",
    response_model=ResourceDetail,
)
def get_patient_resource_detail(
    patient_id: str,
    resource_type: str,
    resource_id: str,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
    version: Annotated[int | None, Query(ge=1)] = None,
) -> ResourceDetail:
    """Retrieve a specific or latest version of a patient's FHIR resource."""
    return service.get_patient_resource_detail(
        db,
        doctor=doctor,
        patient_id=patient_id,
        resource_type=resource_type,
        resource_id=resource_id,
        version=version,
    )


@router.get("/patients/{patient_id}/documents", response_model=list[DocumentLink])
def list_patient_documents(
    patient_id: str,
    _doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
    resource_type: str | None = None,
    resource_id: str | None = None,
    version_id: Annotated[int | None, Query(ge=1)] = None,
) -> list[DocumentLink]:
    """List clinical documents linked to a patient (with optional resource/version filter)."""
    return service.list_patient_document_links(
        db,
        patient_id=patient_id,
        resource_type=resource_type,
        resource_id=resource_id,
        version_id=version_id,
    )


@router.get("/patients/{patient_id}/summary/latest", response_model=PatientSummaryOut)
def get_latest_patient_summary(
    patient_id: str,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
    response: Response,
) -> PatientSummaryOut:
    """Retrieve the latest saved clinical summary for a patient."""
    response.headers["Cache-Control"] = "no-store"
    return service.get_latest_summary(db, doctor=doctor, patient_id=patient_id)


@router.get("/patients/{patient_id}/summaries", response_model=list[PatientSummaryOut])
def list_patient_summaries(
    patient_id: str,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
    response: Response,
) -> list[PatientSummaryOut]:
    """List existing saved clinical summaries for a patient."""
    response.headers["Cache-Control"] = "no-store"
    return service.list_summaries(db, doctor=doctor, patient_id=patient_id)

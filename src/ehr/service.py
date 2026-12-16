"""Service layer for clinical EHR reads, access metadata resolution, and audit logging."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth.deps import audit, get_active_assignment, get_active_break_glass
from src.auth.models import (
    AuditResult,
    DoctorPatient,
    PatientSummary,
    PhiAccessRequest,
    PhiRequestStatus,
    SummaryStatus,
    User,
)
from src.auth.schemas import ALLOWED_PHI_RESOURCES
from src.db import as_utc, utcnow
from src.ehr import repository
from src.ehr.documents import decode_document_reference_text
from src.ehr.models import Patient
from src.ehr.schemas import (
    DocumentLink,
    EncounterOut,
    PatientDetail,
    PatientListItem,
    PatientSummaryOut,
    ResourceDetail,
    ResourceOut,
)


def _summary_status_for_patient(
    db: Session, patient_id: str
) -> Literal["none", "unseen", "confirmed"]:
    latest = repository.get_latest_patient_summary(db, patient_id=patient_id)
    if latest is None:
        return "none"
    if latest.status == SummaryStatus.CONFIRMED.value:
        return "confirmed"
    return "unseen"


def _resolve_access_metadata(
    db: Session, *, doctor_id: int, patient_id: str
) -> tuple[bool, datetime | None, Literal["assignment", "break_glass"], bool]:
    assignment = get_active_assignment(db, doctor_id=doctor_id, patient_id=patient_id)
    break_glass = get_active_break_glass(db, user_id=doctor_id, patient_id=patient_id)
    break_glass_active = break_glass is not None

    if assignment is not None:
        return (
            bool(assignment.can_approve),
            as_utc(assignment.expires_at),
            "assignment",
            break_glass_active,
        )
    if break_glass is not None:
        return (
            False,
            as_utc(break_glass.expires_at),
            "break_glass",
            True,
        )
    return (False, None, "assignment", False)


def list_accessible_patients(db: Session, *, doctor: User) -> list[PatientListItem]:
    """List patients accessible to doctor via active assignments or active break-glass."""
    now = utcnow()
    assignments = db.scalars(
        select(DoctorPatient).where(
            DoctorPatient.doctor_id == doctor.id,
            DoctorPatient.revoked_at.is_(None),
        )
    ).all()
    active_assignments: dict[str, DoctorPatient] = {}
    for row in assignments:
        exp = as_utc(row.expires_at)
        if exp is None or exp > now:
            active_assignments[row.patient_id] = row

    break_glass_rows = db.scalars(
        select(PhiAccessRequest).where(
            PhiAccessRequest.requester_id == doctor.id,
            PhiAccessRequest.status == PhiRequestStatus.ACTIVE.value,
            PhiAccessRequest.revoked_at.is_(None),
        )
    ).all()
    active_bg: dict[str, PhiAccessRequest] = {}
    for row in break_glass_rows:
        exp = as_utc(row.expires_at)
        if exp is None or exp > now:
            active_bg[row.patient_id] = row

    accessible_ids = sorted(set(active_assignments.keys()) | set(active_bg.keys()))
    if not accessible_ids:
        return []

    patients = db.scalars(
        select(Patient).where(Patient.id.in_(accessible_ids)).order_by(Patient.id.asc())
    ).all()

    items: list[PatientListItem] = []
    for patient in patients:
        assignment = active_assignments.get(patient.id)
        bg = active_bg.get(patient.id)
        if assignment is not None:
            access_source: Literal["assignment", "break_glass"] = "assignment"
            can_approve = bool(assignment.can_approve)
            expires_at = as_utc(assignment.expires_at)
        else:
            access_source = "break_glass"
            can_approve = False
            expires_at = as_utc(bg.expires_at) if bg is not None else None

        items.append(
            PatientListItem(
                id=patient.id,
                full_name=patient.full_name,
                gender=patient.gender,
                birth_date=patient.birth_date,
                summary_status=_summary_status_for_patient(db, patient.id),
                can_approve=can_approve,
                expires_at=expires_at,
                access_source=access_source,
                break_glass_active=bg is not None,
            )
        )
    return items


def get_patient_detail(db: Session, *, doctor: User, patient_id: str) -> PatientDetail:
    """Return patient clinical overview, resource counts, and encounters."""
    patient = repository.get_patient_by_id(db, patient_id)
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

    can_approve, expires_at, access_source, bg_active = _resolve_access_metadata(
        db, doctor_id=doctor.id, patient_id=patient_id
    )
    counts = repository.get_resource_counts(db, patient_id=patient_id)
    encounter_rows = repository.list_latest_resources(
        db, patient_id=patient_id, resource_type="Encounter", limit=100, offset=0
    )
    encounters = [
        EncounterOut(
            id=row.resource_id,
            status=row.status,
            effective_at=as_utc(row.effective_at),
            code_text=row.code_text,
        )
        for row in encounter_rows
    ]

    audit(
        db,
        user_id=doctor.id,
        action="VIEW_PATIENT",
        result=AuditResult.SUCCESS.value,
        patient_id=patient_id,
        detail=f"source={access_source}",
    )

    return PatientDetail(
        id=patient.id,
        full_name=patient.full_name,
        gender=patient.gender,
        birth_date=patient.birth_date,
        summary_status=_summary_status_for_patient(db, patient_id),
        can_approve=can_approve,
        expires_at=expires_at,
        access_source=access_source,
        break_glass_active=bg_active,
        resource_counts=counts,
        encounters=encounters,
    )


def list_patient_resources(
    db: Session,
    *,
    patient_id: str,
    resource_type: str | None = None,
    encounter_id: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[ResourceOut]:
    """List latest FHIR resources for a patient with optional type and encounter filter."""
    if resource_type and resource_type not in ALLOWED_PHI_RESOURCES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Unsupported FHIR resource type",
        )
    rows = repository.list_latest_resources(
        db,
        patient_id=patient_id,
        resource_type=resource_type,
        encounter_id=encounter_id,
        limit=limit,
        offset=offset,
    )
    return [ResourceOut.model_validate(row) for row in rows]


def get_patient_resource_detail(
    db: Session,
    *,
    doctor: User,
    patient_id: str,
    resource_type: str,
    resource_id: str,
    version: int | None = None,
) -> ResourceDetail:
    """Return a single FHIR resource (specific or latest version) with decoded text."""
    versions = repository.get_resource_versions(
        db, patient_id=patient_id, resource_type=resource_type, resource_id=resource_id
    )
    if not versions:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found")

    available_versions = [row.version_id for row in versions]
    selected = versions[0]
    if version is not None:
        matched = next((row for row in versions if row.version_id == version), None)
        if matched is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Resource version not found"
            )
        selected = matched

    audit(
        db,
        user_id=doctor.id,
        action="VIEW_RESOURCE",
        result=AuditResult.SUCCESS.value,
        patient_id=patient_id,
        resource=f"{resource_type}/{resource_id}",
        detail=f"version={selected.version_id}",
    )

    return ResourceDetail(
        patient_id=selected.patient_id,
        resource_type=selected.resource_type,
        resource_id=selected.resource_id,
        version_id=selected.version_id,
        encounter_id=selected.encounter_id,
        effective_at=as_utc(selected.effective_at),
        status=selected.status,
        code_system=selected.code_system,
        code=selected.code,
        code_text=selected.code_text,
        last_updated=as_utc(selected.last_updated),
        subject_mismatch=selected.subject_mismatch,
        available_versions=available_versions,
        content_text=decode_document_reference_text(selected.raw),
        raw=selected.raw,
    )


def list_patient_document_links(
    db: Session,
    *,
    patient_id: str,
    resource_type: str | None = None,
    resource_id: str | None = None,
    version_id: int | None = None,
) -> list[DocumentLink]:
    """Return clinical document links for a patient."""
    rows = repository.list_patient_documents(
        db,
        patient_id=patient_id,
        resource_type=resource_type,
        resource_id=resource_id,
        version_id=version_id,
    )
    return [
        DocumentLink(
            id=doc.id,
            title=doc.title,
            form_key=doc.form_key,
            effective_at=as_utc(doc.effective_at),
            stale=is_stale,
            size_bytes=doc.size_bytes,
        )
        for doc, is_stale in rows
    ]


def _summary_to_out(summary: PatientSummary) -> PatientSummaryOut:
    try:
        payload = json.loads(summary.payload_json) if summary.payload_json else {}
    except json.JSONDecodeError:
        payload = {}
    return PatientSummaryOut(
        id=summary.id,
        summary_code=summary.summary_code,
        patient_id=summary.patient_id,
        schema_version=summary.schema_version,
        status=summary.status,
        payload=payload,
        ai_job_id=summary.ai_job_id,
        generated_by=summary.generated_by,
        generated_at=as_utc(summary.generated_at) or utcnow(),
        confirmed_by=summary.confirmed_by,
        confirmed_by_name=summary.confirmed_by_name,
        confirmed_at=as_utc(summary.confirmed_at),
    )


def get_latest_summary(db: Session, *, doctor: User, patient_id: str) -> PatientSummaryOut:
    """Return the latest saved summary for a patient or 404."""
    summary = repository.get_latest_patient_summary(db, patient_id=patient_id)
    if summary is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Summary not found")

    audit(
        db,
        user_id=doctor.id,
        action="VIEW_SUMMARY",
        result=AuditResult.SUCCESS.value,
        patient_id=patient_id,
        detail="mode=latest",
    )
    return _summary_to_out(summary)


def list_summaries(db: Session, *, doctor: User, patient_id: str) -> list[PatientSummaryOut]:
    """Return all saved summaries for a patient ordered newest first."""
    summaries = repository.list_patient_summaries(db, patient_id=patient_id)
    audit(
        db,
        user_id=doctor.id,
        action="VIEW_SUMMARY",
        result=AuditResult.SUCCESS.value,
        patient_id=patient_id,
        detail=f"mode=list;count={len(summaries)}",
    )
    return [_summary_to_out(row) for row in summaries]

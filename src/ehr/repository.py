"""Strictly patient_id-scoped FHIR and clinical document repository queries."""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.auth.models import PatientSummary
from src.ehr.models import Document, DocumentSource, FhirResource, Patient


def get_patient_by_id(db: Session, patient_id: str) -> Patient | None:
    """Fetch a Patient record by primary key."""
    return db.get(Patient, patient_id)


def list_latest_resources(
    db: Session,
    *,
    patient_id: str,
    resource_type: str | None = None,
    encounter_id: str | None = None,
    exclude_subject_mismatch: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> list[FhirResource]:
    """Return latest version per (resource_type, resource_id) scoped to patient_id."""
    latest_subq = (
        select(
            FhirResource.resource_type,
            FhirResource.resource_id,
            func.max(FhirResource.version_id).label("max_ver"),
        )
        .where(FhirResource.patient_id == patient_id)
        .group_by(FhirResource.resource_type, FhirResource.resource_id)
    )
    if resource_type:
        latest_subq = latest_subq.where(FhirResource.resource_type == resource_type)
    subq = latest_subq.subquery()

    stmt = select(FhirResource).join(
        subq,
        (FhirResource.patient_id == patient_id)
        & (FhirResource.resource_type == subq.c.resource_type)
        & (FhirResource.resource_id == subq.c.resource_id)
        & (FhirResource.version_id == subq.c.max_ver),
    )
    if encounter_id:
        stmt = stmt.where(FhirResource.encounter_id == encounter_id)
    if exclude_subject_mismatch:
        stmt = stmt.where(FhirResource.subject_mismatch.is_(False))

    stmt = (
        stmt.order_by(
            FhirResource.effective_at.desc(),
            FhirResource.resource_type.asc(),
            FhirResource.resource_id.asc(),
        )
        .offset(offset)
        .limit(limit)
    )
    return list(db.scalars(stmt).all())


def get_resource_versions(
    db: Session,
    *,
    patient_id: str,
    resource_type: str,
    resource_id: str,
) -> list[FhirResource]:
    """Return all versions for a single FHIR resource scoped to patient_id."""
    stmt = (
        select(FhirResource)
        .where(
            FhirResource.patient_id == patient_id,
            FhirResource.resource_type == resource_type,
            FhirResource.resource_id == resource_id,
        )
        .order_by(FhirResource.version_id.desc())
    )
    return list(db.scalars(stmt).all())


def get_resource_counts(db: Session, *, patient_id: str) -> dict[str, int]:
    """Count distinct latest resources per resource_type for a patient."""
    latest = list_latest_resources(db, patient_id=patient_id, limit=5000, offset=0)
    counts: dict[str, int] = defaultdict(int)
    for row in latest:
        counts[row.resource_type] += 1
    return dict(counts)


def list_patient_documents(
    db: Session,
    *,
    patient_id: str,
    resource_type: str | None = None,
    resource_id: str | None = None,
    version_id: int | None = None,
) -> list[tuple[Document, bool]]:
    """Return clinical documents for a patient with stale-source detection."""
    stmt = select(Document).where(Document.patient_id == patient_id)
    if resource_type or resource_id or version_id is not None:
        stmt = stmt.join(DocumentSource, DocumentSource.document_id == Document.id)
        if resource_type:
            stmt = stmt.where(DocumentSource.resource_type == resource_type)
        if resource_id:
            stmt = stmt.where(DocumentSource.resource_id == resource_id)
        if version_id is not None:
            stmt = stmt.where(DocumentSource.version_id == version_id)

    docs = list(db.scalars(stmt.order_by(Document.effective_at.desc(), Document.id.desc())).all())
    if not docs:
        return []

    doc_ids = [doc.id for doc in docs]
    sources = db.scalars(
        select(DocumentSource).where(DocumentSource.document_id.in_(doc_ids))
    ).all()
    sources_by_doc: dict[int, list[DocumentSource]] = defaultdict(list)
    for src in sources:
        sources_by_doc[src.document_id].append(src)

    latest_versions_rows = db.execute(
        select(
            FhirResource.resource_type,
            FhirResource.resource_id,
            func.max(FhirResource.version_id),
        )
        .where(FhirResource.patient_id == patient_id)
        .group_by(FhirResource.resource_type, FhirResource.resource_id)
    ).all()
    latest_ver_map: dict[tuple[str, str], int] = {
        (rtype, rid): int(max_ver) for rtype, rid, max_ver in latest_versions_rows
    }

    results: list[tuple[Document, bool]] = []
    for doc in docs:
        is_stale = False
        for src in sources_by_doc.get(doc.id, []):
            latest_ver = latest_ver_map.get((src.resource_type, src.resource_id))
            if latest_ver is not None and src.version_id < latest_ver:
                is_stale = True
                break
        results.append((doc, is_stale))
    return results


def list_patient_summaries(db: Session, *, patient_id: str) -> list[PatientSummary]:
    """Return all saved summaries for a patient ordered newest first."""
    stmt = (
        select(PatientSummary)
        .where(PatientSummary.patient_id == patient_id)
        .order_by(PatientSummary.generated_at.desc(), PatientSummary.id.desc())
    )
    return list(db.scalars(stmt).all())


def get_latest_patient_summary(db: Session, *, patient_id: str) -> PatientSummary | None:
    """Return the most recent saved summary for a patient."""
    stmt = (
        select(PatientSummary)
        .where(PatientSummary.patient_id == patient_id)
        .order_by(PatientSummary.generated_at.desc(), PatientSummary.id.desc())
        .limit(1)
    )
    return db.scalar(stmt)

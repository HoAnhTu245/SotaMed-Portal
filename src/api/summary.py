"""Clinical summary generation, section reads, HITL edits, and confirmation routes."""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.api.summary_edits import DoctorEdits, validate_and_apply_edits
from src.api.summary_schemas import SummarySectionOut, SummaryView
from src.auth.deps import audit, check_patient_access, require_doctor, require_patient_access
from src.auth.models import (
    AiJob,
    AiJobStatus,
    AiJobType,
    AuditResult,
    HitlStatus,
    PatientSummary,
    SummaryStatus,
    User,
)
from src.db import as_utc, get_db, utcnow
from src.ehr import repository
from src.services.llm import LlmServiceError
from src.summary.pipeline import SUMMARY_SECTIONS, build_summary_payload, execute_summary_job

router = APIRouter(prefix="/api/v1", tags=["summary"])


def _to_summary_view(row: PatientSummary, *, cache_hit: bool = False) -> SummaryView:
    try:
        payload = json.loads(row.payload_json) if row.payload_json else {}
    except json.JSONDecodeError:
        payload = {}
    return SummaryView(
        id=row.id,
        summary_code=row.summary_code,
        patient_id=row.patient_id,
        schema_version=row.schema_version,
        status=row.status,
        payload=payload,
        cache_hit=cache_hit,
        ai_job_id=row.ai_job_id,
        generated_by=row.generated_by,
        generated_at=as_utc(row.generated_at) or utcnow(),
        confirmed_by=row.confirmed_by,
        confirmed_by_name=row.confirmed_by_name,
        confirmed_at=as_utc(row.confirmed_at),
    )


@router.post(
    "/patients/{patient_id}/summary",
    response_model=SummaryView,
    status_code=status.HTTP_201_CREATED,
)
def generate_patient_summary(
    patient_id: str,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
    response: Response,
) -> SummaryView:
    """Create a RUNNING AiJob, execute the summary pipeline, and persist a DRAFT summary."""
    response.headers["Cache-Control"] = "no-store"
    job = AiJob(
        job_type=AiJobType.SUMMARY_GENERATION.value,
        patient_id=patient_id,
        requested_by=doctor.id,
        status=AiJobStatus.RUNNING.value,
        pipeline_version="summary-v2",
        origin_auth_valid=True,
        hitl_status=HitlStatus.NOT_APPLICABLE.value,
        started_at=utcnow(),
        created_at=utcnow(),
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    try:
        summary, cache_hit = execute_summary_job(db, job=job, actor_id=doctor.id)
    except LlmServiceError as exc:
        http_status = (
            status.HTTP_503_SERVICE_UNAVAILABLE
            if exc.error_code in ("SUMMARY_BLOCK_UNAVAILABLE", "AI_JOB_TIMEOUT")
            else status.HTTP_500_INTERNAL_SERVER_ERROR
        )
        raise HTTPException(
            status_code=http_status,
            detail={"error_code": exc.error_code, "message": exc.error_summary},
        ) from exc

    return _to_summary_view(summary, cache_hit=cache_hit)


@router.get("/patients/{patient_id}/summary/{section}", response_model=SummarySectionOut)
def get_summary_section(
    patient_id: str,
    section: str,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
) -> SummarySectionOut:
    """Return a single summary section (from latest saved summary or fresh build)."""
    if section not in SUMMARY_SECTIONS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Summary section not found"
        )

    latest = repository.get_latest_patient_summary(db, patient_id=patient_id)
    if latest is not None:
        try:
            payload = json.loads(latest.payload_json)
        except json.JSONDecodeError:
            payload = {}
    else:
        patient = repository.get_patient_by_id(db, patient_id)
        if patient is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
        payload, _ = build_summary_payload(db, patient=patient)
        db.commit()

    audit(
        db,
        user_id=doctor.id,
        action="VIEW_SUMMARY",
        result=AuditResult.SUCCESS.value,
        patient_id=patient_id,
        detail=f"mode={section}",
    )
    return SummarySectionOut(patient_id=patient_id, section=section, data=payload.get(section))


@router.patch("/summaries/{summary_id}", response_model=SummaryView)
def edit_summary(
    summary_id: int,
    payload: DoctorEdits,
    doctor: Annotated[User, Depends(require_doctor)],
    db: Annotated[Session, Depends(get_db)],
) -> SummaryView:
    """Apply DoctorEdits to a summary, creating a new DRAFT row (preserving history)."""
    base = db.get(PatientSummary, summary_id)
    if base is None or not check_patient_access(db, user=doctor, patient_id=base.patient_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Summary not found")

    newer = db.scalar(
        select(PatientSummary)
        .where(
            PatientSummary.patient_id == base.patient_id,
            PatientSummary.id > base.id,
        )
        .limit(1)
    )
    if newer is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A newer summary already exists for this patient",
        )

    base_payload = json.loads(base.payload_json) if base.payload_json else {}
    updated_payload = validate_and_apply_edits(base_payload=base_payload, edits=payload)

    max_id = db.scalar(select(func.max(PatientSummary.id))) or base.id
    next_id = int(max_id) + 1
    new_row = PatientSummary(
        summary_code=f"SUM-{next_id:04d}",
        patient_id=base.patient_id,
        schema_version=base.schema_version,
        status=SummaryStatus.DRAFT.value,
        payload_json=json.dumps(updated_payload, ensure_ascii=False),
        ai_job_id=base.ai_job_id,
        generated_by=doctor.id,
        generated_at=utcnow(),
    )
    db.add(new_row)
    db.commit()
    db.refresh(new_row)

    audit(
        db,
        user_id=doctor.id,
        action="EDIT_SUMMARY",
        result=AuditResult.SUCCESS.value,
        patient_id=base.patient_id,
        resource=f"summary/{new_row.summary_code}",
        detail=f"count={len(payload.blocks)}",
    )
    return _to_summary_view(new_row)


@router.post("/summaries/{summary_id}/confirm", response_model=SummaryView)
def confirm_summary(
    summary_id: int,
    doctor: Annotated[User, Depends(require_doctor)],
    db: Annotated[Session, Depends(get_db)],
) -> SummaryView:
    """Idempotently confirm a PatientSummary and mark its linked AiJob HITL as APPROVED."""
    row = db.get(PatientSummary, summary_id)
    if row is None or not check_patient_access(db, user=doctor, patient_id=row.patient_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Summary not found")

    if row.status != SummaryStatus.CONFIRMED.value:
        row.status = SummaryStatus.CONFIRMED.value
        row.confirmed_by = doctor.id
        row.confirmed_by_name = doctor.full_name
        row.confirmed_at = utcnow()

    if row.ai_job_id is not None:
        job = db.get(AiJob, row.ai_job_id)
        if job is not None:
            job.hitl_status = HitlStatus.APPROVED.value

    db.commit()
    db.refresh(row)

    audit(
        db,
        user_id=doctor.id,
        action="CONFIRM_SUMMARY",
        result=AuditResult.SUCCESS.value,
        patient_id=row.patient_id,
        resource=f"summary/{row.summary_code}",
        detail="status=CONFIRMED",
    )
    return _to_summary_view(row)

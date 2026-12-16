"""Six-block clinical summary pipeline with de-identification, L2 cache, and AiJob lifecycle."""

from __future__ import annotations

import json
import time
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.auth.deps import audit
from src.auth.models import (
    AiJob,
    AiJobStatus,
    AuditResult,
    HitlStatus,
    PatientSummary,
    SummaryStatus,
)
from src.config import get_settings
from src.core.guardrails import mask_pii
from src.db import as_utc, release_connection, utcnow
from src.ehr import repository
from src.ehr.models import FhirResource, Patient
from src.services.llm import LlmServiceError, classify_llm_error, generate_text
from src.summary.cache import compute_summary_input_hash, get_cached_section, put_cached_section

SUMMARY_SECTIONS: tuple[str, ...] = (
    "overview",
    "labs",
    "medications",
    "history",
    "last_visit",
    "block_status",
    "attention",
)


def _source_ref(row: FhirResource) -> dict[str, Any]:
    return {
        "resource_type": row.resource_type,
        "resource_id": row.resource_id,
        "version_id": row.version_id,
    }


def _build_overview_and_labs(
    patient: Patient, resources: list[FhirResource]
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    conditions = [r for r in resources if r.resource_type == "Condition"]
    observations = [r for r in resources if r.resource_type == "Observation"]
    meds = [r for r in resources if r.resource_type in ("MedicationRequest", "MedicationStatement")]
    sources = [_source_ref(r) for r in resources]

    overview = {
        "patient_id": patient.id,
        "full_name": patient.full_name,
        "gender": patient.gender,
        "birth_date": patient.birth_date.isoformat() if patient.birth_date else None,
        "main_conditions": [
            {
                "code": c.code,
                "text": c.code_text or "Chưa phân loại",
                "source": _source_ref(c),
            }
            for c in conditions
        ],
        "active_med_count": len(meds),
    }
    labs = {
        "title": "Chỉ số",
        "column": "left",
        "locked": True,
        "items": [
            {
                "code": obs.code,
                "label": obs.code_text or obs.resource_id,
                "effective_at": as_utc(obs.effective_at).isoformat() if obs.effective_at else None,
                "source": _source_ref(obs),
            }
            for obs in observations[:12]
        ],
    }
    return overview, labs, sources


def _generate_cached_llm_section(
    db: Session,
    *,
    section: str,
    patient: Patient,
    resources: list[FhirResource],
    deid_context: str,
) -> tuple[dict[str, Any], bool]:
    settings = get_settings()
    model = settings.MODEL_GENERATE
    input_hash = compute_summary_input_hash(
        section=section,
        patient_id=patient.id,
        resources=resources,
        model=model,
    )
    if settings.SUMMARY_LLM_CACHE:
        cached = get_cached_section(
            db, section=section, patient_id=patient.id, input_hash=input_hash
        )
        if cached is not None:
            return dict(cached.output), True

    conditions = [r for r in resources if r.resource_type == "Condition"]
    encounters = [r for r in resources if r.resource_type == "Encounter"]
    meds = [r for r in resources if r.resource_type in ("MedicationRequest", "MedicationStatement")]

    if section == "history":
        mock_obj = {
            "blocks": [
                {
                    "title": "Bệnh nền",
                    "entries": [
                        {
                            "text": c.code_text or c.code or "Bệnh mạn tính",
                            "source": _source_ref(c),
                        }
                        for c in conditions
                    ],
                }
            ]
        }
    else:
        latest_enc = encounters[0] if encounters else None
        mock_obj = {
            "encounter_id": latest_enc.resource_id if latest_enc else None,
            "date": (
                as_utc(latest_enc.effective_at).isoformat()
                if latest_enc and latest_enc.effective_at
                else None
            ),
            "items": [
                {
                    "text": (
                        f"Khám theo dõi ({latest_enc.status or 'finished'})"
                        if latest_enc
                        else "Chưa có lần khám gần nhất"
                    ),
                    "source": _source_ref(latest_enc) if latest_enc else None,
                }
            ],
            "medications_count": len(meds),
        }

    completion = generate_text(
        system_prompt=(
            "Bạn là trợ lý tổng hợp hồ sơ lâm sàng SotaMed. Chỉ dùng dữ liệu đã ẩn danh "
            "và trả về JSON hợp lệ."
        ),
        user_prompt=f"Tạo phần {section} từ dữ liệu đã ẩn danh:\n{deid_context}",
        model=model,
        mock_response=json.dumps(mock_obj, ensure_ascii=False),
        domain="summary",
    )
    parsed = json.loads(completion.content)
    if not isinstance(parsed, dict):
        raise ValueError("Summary LLM output must be a JSON object")

    if settings.SUMMARY_LLM_CACHE:
        put_cached_section(
            db,
            section=section,
            patient_id=patient.id,
            input_hash=input_hash,
            model=completion.model,
            output=parsed,
        )
    return parsed, False


def build_summary_payload(db: Session, *, patient: Patient) -> tuple[dict[str, Any], bool]:
    """Build the 6-block summary payload and report whether all LLM sections hit cache."""
    resources = repository.list_latest_resources(
        db, patient_id=patient.id, exclude_subject_mismatch=True, limit=500, offset=0
    )
    overview, labs, sources = _build_overview_and_labs(patient, resources)

    raw_context_lines = [
        (
            f"{r.resource_type}/{r.resource_id}@{r.version_id}: "
            f"{r.code or ''} {r.code_text or ''}"
        ).strip()
        for r in resources
    ]
    deid_context = mask_pii(
        "\n".join(raw_context_lines),
        patient_name=patient.full_name,
        patient_id=patient.id,
    )

    history_block, hit_history = _generate_cached_llm_section(
        db,
        section="history",
        patient=patient,
        resources=resources,
        deid_context=deid_context,
    )
    last_visit_block, hit_last_visit = _generate_cached_llm_section(
        db,
        section="last_visit",
        patient=patient,
        resources=resources,
        deid_context=deid_context,
    )

    meds = [r for r in resources if r.resource_type in ("MedicationRequest", "MedicationStatement")]
    medications = {
        "diabetes": [],
        "cardio": [],
        "other": [
            {"text": m.code_text or m.code or m.resource_id, "source": _source_ref(m)} for m in meds
        ],
        "stopped": [],
    }
    attention: list[dict[str, Any]] = []
    block_status = {
        sec: {"status": "ok", "reason": None}
        for sec in ("overview", "labs", "medications", "history", "last_visit", "attention")
    }

    payload: dict[str, Any] = {
        "overview": overview,
        "labs": labs,
        "medications": medications,
        "history": history_block,
        "last_visit": last_visit_block,
        "attention": attention,
        "block_status": block_status,
        "sources": sources,
    }
    return payload, (hit_history and hit_last_visit)


def _next_summary_code(db: Session) -> str:
    max_id = db.scalar(select(func.max(PatientSummary.id))) or 0
    return f"SUM-{int(max_id) + 1:04d}"


def execute_summary_job(
    db: Session,
    *,
    job: AiJob,
    actor_id: int,
) -> tuple[PatientSummary, bool]:
    """Execute summary generation for an existing RUNNING AiJob and persist PatientSummary."""
    started_perf = time.perf_counter()
    # Release active DB transaction before calling LLM/cache pipeline
    release_connection(db)

    try:
        if not job.patient_id:
            raise LlmServiceError("FHIR_FETCH", "Thiếu mã bệnh nhân cho tác vụ tóm tắt.")
        patient = repository.get_patient_by_id(db, job.patient_id)
        if patient is None:
            raise LlmServiceError("FHIR_FETCH", "Không tìm thấy hồ sơ bệnh nhân trong kho dữ liệu.")

        payload, cache_hit = build_summary_payload(db, patient=patient)
        duration_ms = max(1, int((time.perf_counter() - started_perf) * 1000))

        summary = PatientSummary(
            summary_code=_next_summary_code(db),
            patient_id=patient.id,
            schema_version="2.0",
            status=SummaryStatus.DRAFT.value,
            payload_json=json.dumps(payload, ensure_ascii=False),
            ai_job_id=job.id,
            generated_by=actor_id,
            generated_at=utcnow(),
        )
        db.add(summary)

        job.status = AiJobStatus.COMPLETED.value
        job.hitl_status = HitlStatus.PENDING_REVIEW.value
        job.duration_ms = duration_ms
        job.finished_at = utcnow()
        job.error_code = None
        job.error_summary = None
        job.retryable = False
        db.commit()
        db.refresh(summary)

        audit(
            db,
            user_id=actor_id,
            action="GENERATE_SUMMARY",
            result=AuditResult.SUCCESS.value,
            patient_id=patient.id,
            resource=f"summary/{summary.summary_code}",
            detail=f"job={job.id};dur_ms={duration_ms};mode={'cache' if cache_hit else 'live'}",
        )
        return summary, cache_hit
    except Exception as exc:
        db.rollback()
        err_code, err_summary, retryable = classify_llm_error(exc, domain="summary")
        duration_ms = max(1, int((time.perf_counter() - started_perf) * 1000))

        persisted_job = db.get(AiJob, job.id)
        if persisted_job is not None:
            persisted_job.status = AiJobStatus.FAILED.value
            persisted_job.error_code = err_code
            persisted_job.error_summary = err_summary
            persisted_job.retryable = retryable
            persisted_job.duration_ms = duration_ms
            persisted_job.finished_at = utcnow()
            db.commit()

        audit(
            db,
            user_id=actor_id,
            action="GENERATE_SUMMARY",
            result=AuditResult.FAIL.value,
            patient_id=job.patient_id,
            resource=f"ai_job/{job.id}",
            detail=f"job={job.id};dur_ms={duration_ms};reason={err_code}",
        )
        raise LlmServiceError(err_code, err_summary, retryable=retryable) from exc

"""Doctor Portal External Prescription OCR scan, save, list, and soft-delete routes."""

from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth.deps import audit, require_patient_access
from src.auth.models import AiJob, AiJobStatus, AiJobType, AuditResult, HitlStatus, User
from src.config import get_settings
from src.db import as_utc, get_db, release_connection, utcnow
from src.ocr.checks import (
    RxImageValidationError,
    decode_and_validate_jpeg,
    has_uncertain_marker,
    parse_rx_date,
)
from src.ocr.reader import OcrReaderError, read_prescription_image
from src.ocr.store import ExternalRx, RxScan, RxScanStatus

router = APIRouter(prefix="/api/v1", tags=["external-rx"])


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image_b64: str = Field(min_length=1)


class ScanResult(BaseModel):
    scan_id: int
    status: str
    facility: str | None = None
    rx_date: str | None = None
    prescription_code: str | None = None
    patient_check: str
    leak: bool = False
    lines: list[dict[str, Any]]
    duration_ms: int


class SaveExternalRxRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scan_ids: list[int] = Field(min_length=1, max_length=3)
    rx_date: date | None = None
    facility: str | None = Field(default=None, max_length=200)
    prescription_code: str | None = Field(default=None, max_length=100)
    patient_confirmed: bool = False
    confirm_duplicate: bool = False
    lines: list[dict[str, Any]] = Field(min_length=1, max_length=50)


class ExternalRxOut(BaseModel):
    id: int
    patient_id: str
    doctor_id: int
    scan_id: int | None = None
    created_at: datetime
    rx_date: date | None = None
    facility: str | None = None
    prescription_code: str | None = None
    patient_confirmed: bool
    lines: list[dict[str, Any]]


def _require_ocr_enabled() -> None:
    if not get_settings().OCR_RX_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "OCR_DISABLED", "message": "External Rx OCR is disabled"},
        )


def _to_external_rx_out(row: ExternalRx) -> ExternalRxOut:
    try:
        lines = json.loads(row.lines_json) if row.lines_json else []
    except json.JSONDecodeError:
        lines = []
    return ExternalRxOut(
        id=row.id,
        patient_id=row.patient_id,
        doctor_id=row.doctor_id,
        scan_id=row.scan_id,
        created_at=as_utc(row.created_at) or utcnow(),
        rx_date=row.rx_date,
        facility=row.facility,
        prescription_code=row.prescription_code,
        patient_confirmed=row.patient_confirmed,
        lines=lines,
    )


@router.get("/patients/{patient_id}/external-rx", response_model=list[ExternalRxOut])
def list_external_rx(
    patient_id: str,
    _doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ExternalRxOut]:
    """List saved non-deleted external prescriptions for a patient."""
    _require_ocr_enabled()
    rows = db.scalars(
        select(ExternalRx)
        .where(ExternalRx.patient_id == patient_id, ExternalRx.deleted_at.is_(None))
        .order_by(ExternalRx.created_at.desc(), ExternalRx.id.desc())
    ).all()
    return [_to_external_rx_out(row) for row in rows]


@router.post("/patients/{patient_id}/external-rx/scan", response_model=ScanResult)
def scan_external_rx(
    patient_id: str,
    payload: ScanRequest,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
    response: Response,
) -> ScanResult:
    """Validate masked JPEG, enforce daily scan cap, run Vision OCR, and log AiJob."""
    response.headers["Cache-Control"] = "no-store"
    _require_ocr_enabled()
    settings = get_settings()

    cutoff_24h = utcnow() - timedelta(hours=24)
    recent_scans = db.scalars(select(RxScan).where(RxScan.at >= cutoff_24h)).all()
    if len(recent_scans) >= settings.OCR_RX_DAILY_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"error_code": "DAILY_LIMIT", "message": "Daily OCR scan limit reached"},
        )

    try:
        _, _, _ = decode_and_validate_jpeg(payload.image_b64)
    except RxImageValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"error_code": exc.error_code, "message": exc.message},
        ) from exc

    started_perf = time.perf_counter()
    scan = RxScan(
        patient_id=patient_id,
        doctor_id=doctor.id,
        at=utcnow(),
        status=RxScanStatus.PENDING.value,
    )
    job = AiJob(
        job_type=AiJobType.EXTERNAL_RX_OCR.value,
        patient_id=patient_id,
        requested_by=doctor.id,
        status=AiJobStatus.RUNNING.value,
        pipeline_version="ocr-v1",
        origin_auth_valid=True,
        hitl_status=HitlStatus.NOT_APPLICABLE.value,
        started_at=utcnow(),
        created_at=utcnow(),
    )
    db.add_all([scan, job])
    db.commit()
    db.refresh(scan)
    db.refresh(job)
    release_connection(db)

    try:
        result = read_prescription_image(image_b64=payload.image_b64)
    except OcrReaderError as exc:
        duration_ms = max(1, int((time.perf_counter() - started_perf) * 1000))
        scan.status = (
            exc.error_code
            if exc.error_code in (RxScanStatus.HANDWRITTEN.value, RxScanStatus.EMPTY.value)
            else RxScanStatus.FAIL.value
        )
        scan.duration_ms = duration_ms
        job.status = AiJobStatus.FAILED.value
        job.error_code = exc.error_code
        job.error_summary = exc.message
        job.retryable = exc.retryable
        job.duration_ms = duration_ms
        job.finished_at = utcnow()
        db.commit()

        audit(
            db,
            user_id=doctor.id,
            action="EXTERNAL_RX_SCAN",
            result=AuditResult.FAIL.value,
            patient_id=patient_id,
            resource=f"rx_scan/{scan.id}",
            detail=f"job={job.id};dur_ms={duration_ms};reason={exc.error_code}",
        )
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error_code": exc.error_code, "message": exc.message},
        ) from exc

    duration_ms = max(1, int((time.perf_counter() - started_perf) * 1000))
    scan.status = RxScanStatus.OK.value
    scan.duration_ms = duration_ms
    scan.lines = len(result.lines)
    scan.tokens_in = result.tokens_in
    scan.tokens_out = result.tokens_out
    scan.cost_usd = result.cost_usd
    scan.patient_check = result.patient_check

    job.status = AiJobStatus.COMPLETED.value
    job.duration_ms = duration_ms
    job.finished_at = utcnow()
    db.commit()

    audit(
        db,
        user_id=doctor.id,
        action="EXTERNAL_RX_SCAN",
        result=AuditResult.SUCCESS.value,
        patient_id=patient_id,
        resource=f"rx_scan/{scan.id}",
        detail=(
            f"job={job.id};dur_ms={duration_ms};lines={len(result.lines)};"
            f"patient={result.patient_check};leak={'true' if result.leak else 'false'}"
        ),
    )

    parsed_date = parse_rx_date(result.rx_date)
    return ScanResult(
        scan_id=scan.id,
        status=scan.status,
        facility=result.facility,
        rx_date=parsed_date.isoformat() if parsed_date else result.rx_date,
        prescription_code=result.prescription_code,
        patient_check=result.patient_check,
        leak=result.leak,
        lines=result.lines,
        duration_ms=duration_ms,
    )


@router.post(
    "/patients/{patient_id}/external-rx",
    response_model=ExternalRxOut,
    status_code=status.HTTP_201_CREATED,
)
def save_external_rx(
    patient_id: str,
    payload: SaveExternalRxRequest,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
) -> ExternalRxOut:
    """Save doctor-reviewed external prescription after validating lines, date, and scan IDs."""
    _require_ocr_enabled()

    if payload.rx_date is not None and payload.rx_date > utcnow().date():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Prescription date cannot be in the future",
        )

    if has_uncertain_marker(payload.lines):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Resolve all [?] uncertain items before saving",
        )

    scans = db.scalars(select(RxScan).where(RxScan.id.in_(payload.scan_ids))).all()
    if len(scans) != len(set(payload.scan_ids)) or any(
        s.patient_id != patient_id or s.doctor_id != doctor.id or s.status != RxScanStatus.OK.value
        for s in scans
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid scan_ids for this patient and doctor",
        )

    if any(s.patient_check != "match" for s in scans) and not payload.patient_confirmed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Patient identity confirmation required when scan check is mismatch/missing",
        )

    if payload.prescription_code:
        existing_dup = db.scalar(
            select(ExternalRx).where(
                ExternalRx.patient_id == patient_id,
                ExternalRx.prescription_code == payload.prescription_code,
                ExternalRx.deleted_at.is_(None),
            )
        )
        if existing_dup is not None and not payload.confirm_duplicate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Duplicate prescription_code for this patient",
            )

    rx = ExternalRx(
        patient_id=patient_id,
        doctor_id=doctor.id,
        scan_id=payload.scan_ids[0],
        created_at=utcnow(),
        rx_date=payload.rx_date,
        facility=payload.facility.strip() if payload.facility else None,
        prescription_code=(
            payload.prescription_code.strip() if payload.prescription_code else None
        ),
        patient_confirmed=payload.patient_confirmed,
        lines_json=json.dumps(payload.lines, ensure_ascii=False),
    )
    db.add(rx)
    db.commit()
    db.refresh(rx)

    audit(
        db,
        user_id=doctor.id,
        action="EXTERNAL_RX_SAVE",
        result=AuditResult.SUCCESS.value,
        patient_id=patient_id,
        resource=f"external_rx/{rx.id}",
        detail=f"lines={len(payload.lines)}",
    )
    return _to_external_rx_out(rx)


@router.delete("/patients/{patient_id}/external-rx/{rx_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_external_rx(
    patient_id: str,
    rx_id: int,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Soft-delete an external prescription by its owner doctor."""
    _require_ocr_enabled()
    rx = db.get(ExternalRx, rx_id)
    if (
        rx is None
        or rx.patient_id != patient_id
        or rx.doctor_id != doctor.id
        or rx.deleted_at is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="External prescription not found"
        )

    rx.deleted_at = utcnow()
    db.commit()

    audit(
        db,
        user_id=doctor.id,
        action="EXTERNAL_RX_DELETE",
        result=AuditResult.SUCCESS.value,
        patient_id=patient_id,
        resource=f"external_rx/{rx.id}",
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)

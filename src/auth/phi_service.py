"""Shared service helpers for break-glass PHI access workflow and lazy expiration."""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from src.auth.deps import audit, get_active_assignment
from src.auth.models import (
    AuditResult,
    DoctorPatient,
    PhiAccessRequest,
    PhiRequestStatus,
    User,
)
from src.auth.schemas import PhiRequestCreate, PhiRequestOut
from src.db import as_utc, utcnow
from src.ehr.models import Patient


def lazy_expire_phi_requests(db: Session) -> int:
    """Transition overdue ACTIVE PHI requests to EXPIRED in UTC."""
    now = utcnow()
    active_rows = db.scalars(
        select(PhiAccessRequest).where(PhiAccessRequest.status == PhiRequestStatus.ACTIVE.value)
    ).all()
    expired_count = 0
    for row in active_rows:
        exp = as_utc(row.expires_at)
        if exp is not None and exp <= now:
            row.status = PhiRequestStatus.EXPIRED.value
            expired_count += 1
    if expired_count > 0:
        db.commit()
    return expired_count


def to_phi_request_out(db: Session, row: PhiAccessRequest) -> PhiRequestOut:
    """Serialize PhiAccessRequest ORM row to PhiRequestOut."""
    requester = db.scalar(
        select(User).options(joinedload(User.role)).where(User.id == row.requester_id)
    )
    resources = [item for item in (row.resources_csv or "").split(",") if item]
    return PhiRequestOut(
        id=row.id,
        incident_code=row.incident_code,
        patient_id=row.patient_id,
        requester_id=row.requester_id,
        requester_username=requester.username if requester else None,
        requester_role=requester.role.code if requester and requester.role else None,
        reason=row.reason,
        resources=resources,
        duration_minutes=row.duration_minutes,
        status=row.status,
        decided_by=row.decided_by,
        decision_note=row.decision_note,
        decided_at=as_utc(row.decided_at),
        expires_at=as_utc(row.expires_at),
        revoked_at=as_utc(row.revoked_at),
        created_at=as_utc(row.created_at) or utcnow(),
    )


def create_phi_request(
    db: Session,
    *,
    requester: User,
    payload: PhiRequestCreate,
    enforce_unassigned_for_doctor: bool = False,
) -> PhiRequestOut:
    """Create a PENDING_APPROVAL PHI access request and record Zero-PHI audit."""
    lazy_expire_phi_requests(db)

    patient = db.get(Patient, payload.patient_id)
    if patient is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown patient_id")

    if enforce_unassigned_for_doctor:
        if (
            get_active_assignment(db, doctor_id=requester.id, patient_id=payload.patient_id)
            is not None
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Doctor already has an active assignment for this patient",
            )
        existing_req = db.scalar(
            select(PhiAccessRequest).where(
                PhiAccessRequest.requester_id == requester.id,
                PhiAccessRequest.patient_id == payload.patient_id,
                PhiAccessRequest.status.in_(
                    [PhiRequestStatus.PENDING_APPROVAL.value, PhiRequestStatus.ACTIVE.value]
                ),
            )
        )
        if existing_req is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active or pending break-glass request already exists",
            )

    incident_code = (
        payload.incident_code.strip()
        if payload.incident_code
        else f"INC-{uuid4().hex[:8].upper()}"
    )
    req = PhiAccessRequest(
        incident_code=incident_code,
        patient_id=payload.patient_id,
        requester_id=requester.id,
        reason=payload.reason.strip(),
        resources_csv=",".join(payload.resources),
        duration_minutes=payload.duration_minutes,
        status=PhiRequestStatus.PENDING_APPROVAL.value,
        created_at=utcnow(),
    )
    db.add(req)
    db.commit()
    db.refresh(req)

    audit(
        db,
        user_id=requester.id,
        action="ACCESS_REQUESTED",
        result=AuditResult.SUCCESS.value,
        patient_id=req.patient_id,
        resource=f"phi_request/{req.id}",
        detail=f"status={req.status};request_id={req.id}",
    )
    return to_phi_request_out(db, req)


def decide_phi_request(
    db: Session,
    *,
    req: PhiAccessRequest,
    decider: User,
    approve: bool,
    note: str | None = None,
    duration_minutes: int | None = None,
) -> PhiRequestOut:
    """Approve or reject a PENDING_APPROVAL PHI access request."""
    lazy_expire_phi_requests(db)
    db.refresh(req)

    if req.requester_id == decider.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot decide on your own PHI access request",
        )

    if req.status != PhiRequestStatus.PENDING_APPROVAL.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot decide request in status {req.status}",
        )

    now = utcnow()
    req.decided_by = decider.id
    req.decision_note = note.strip() if note else None
    req.decided_at = now

    if approve:
        eff_duration = duration_minutes if duration_minutes is not None else req.duration_minutes
        req.duration_minutes = eff_duration
        req.status = PhiRequestStatus.ACTIVE.value
        req.expires_at = now + timedelta(minutes=eff_duration)
        action = "ACCESS_APPROVED"
    else:
        req.status = PhiRequestStatus.REJECTED.value
        action = "ACCESS_REJECTED"

    db.commit()
    db.refresh(req)

    audit(
        db,
        user_id=decider.id,
        action=action,
        result=AuditResult.SUCCESS.value,
        patient_id=req.patient_id,
        resource=f"phi_request/{req.id}",
        detail=f"status={req.status};request_id={req.id}",
    )
    return to_phi_request_out(db, req)


def revoke_phi_request(
    db: Session,
    *,
    req: PhiAccessRequest,
    actor: User,
    note: str | None = None,
) -> PhiRequestOut:
    """Revoke a PENDING_APPROVAL or ACTIVE PHI access request."""
    lazy_expire_phi_requests(db)
    db.refresh(req)

    if req.status not in (
        PhiRequestStatus.PENDING_APPROVAL.value,
        PhiRequestStatus.ACTIVE.value,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot revoke request in status {req.status}",
        )

    now = utcnow()
    req.status = PhiRequestStatus.REVOKED.value
    req.revoked_at = now
    if note:
        req.decision_note = note.strip()

    db.commit()
    db.refresh(req)

    audit(
        db,
        user_id=actor.id,
        action="ACCESS_REVOKED",
        result=AuditResult.SUCCESS.value,
        patient_id=req.patient_id,
        resource=f"phi_request/{req.id}",
        detail=f"status={req.status};request_id={req.id}",
    )
    return to_phi_request_out(db, req)


def approvable_patient_ids_for_doctor(db: Session, *, doctor_id: int) -> set[str]:
    """Return patient_ids where doctor has an active assignment with can_approve=True."""
    now = utcnow()
    rows = db.scalars(
        select(DoctorPatient).where(
            DoctorPatient.doctor_id == doctor_id,
            DoctorPatient.can_approve.is_(True),
            DoctorPatient.revoked_at.is_(None),
        )
    ).all()
    result: set[str] = set()
    for row in rows:
        exp = as_utc(row.expires_at)
        if exp is None or exp > now:
            result.add(row.patient_id)
    return result

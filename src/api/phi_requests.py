"""Doctor PHI break-glass request and approval routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from src.auth.deps import get_active_assignment, require_doctor
from src.auth.models import PhiAccessRequest, PhiRequestStatus, User
from src.auth.phi_service import (
    approvable_patient_ids_for_doctor,
    create_phi_request,
    decide_phi_request,
    lazy_expire_phi_requests,
    revoke_phi_request,
    to_phi_request_out,
)
from src.auth.schemas import (
    PhiDecisionRequest,
    PhiRequestCreate,
    PhiRequestOut,
    PhiRevokeRequest,
)
from src.db import get_db

router = APIRouter(prefix="/api/v1/phi-requests", tags=["phi-requests"])


@router.post("", response_model=PhiRequestOut, status_code=status.HTTP_201_CREATED)
def request_break_glass_access(
    payload: PhiRequestCreate,
    doctor: Annotated[User, Depends(require_doctor)],
    db: Annotated[Session, Depends(get_db)],
) -> PhiRequestOut:
    """Doctor requests emergency break-glass PHI access for an unassigned/expired patient."""
    return create_phi_request(
        db,
        requester=doctor,
        payload=payload,
        enforce_unassigned_for_doctor=True,
    )


@router.get("", response_model=list[PhiRequestOut])
def list_my_phi_requests(
    doctor: Annotated[User, Depends(require_doctor)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[PhiRequestOut]:
    """List break-glass PHI access requests created by the current doctor."""
    lazy_expire_phi_requests(db)
    stmt = select(PhiAccessRequest).where(PhiAccessRequest.requester_id == doctor.id)
    if status_filter:
        stmt = stmt.where(PhiAccessRequest.status == status_filter)
    rows = db.scalars(stmt.order_by(PhiAccessRequest.id.desc()).limit(limit)).all()
    return [to_phi_request_out(db, row) for row in rows]


@router.get("/pending", response_model=list[PhiRequestOut])
def list_pending_phi_approvals(
    doctor: Annotated[User, Depends(require_doctor)],
    db: Annotated[Session, Depends(get_db)],
) -> list[PhiRequestOut]:
    """List PENDING_APPROVAL PHI requests for patients where doctor has can_approve=True."""
    lazy_expire_phi_requests(db)
    approvable_pids = approvable_patient_ids_for_doctor(db, doctor_id=doctor.id)
    if not approvable_pids:
        return []
    rows = db.scalars(
        select(PhiAccessRequest)
        .where(
            PhiAccessRequest.status == PhiRequestStatus.PENDING_APPROVAL.value,
            PhiAccessRequest.patient_id.in_(approvable_pids),
            PhiAccessRequest.requester_id != doctor.id,
        )
        .order_by(PhiAccessRequest.id.desc())
    ).all()
    return [to_phi_request_out(db, row) for row in rows]


@router.get("/doctor", response_model=list[PhiRequestOut])
def list_doctor_phi_requests(
    doctor: Annotated[User, Depends(require_doctor)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[PhiRequestOut]:
    """List PHI requests relevant to doctor (approvable patients or own requests)."""
    lazy_expire_phi_requests(db)
    approvable_pids = approvable_patient_ids_for_doctor(db, doctor_id=doctor.id)
    if approvable_pids:
        scope_cond = or_(
            PhiAccessRequest.patient_id.in_(approvable_pids),
            PhiAccessRequest.requester_id == doctor.id,
        )
    else:
        scope_cond = PhiAccessRequest.requester_id == doctor.id

    stmt = select(PhiAccessRequest).where(scope_cond)
    if status_filter:
        stmt = stmt.where(PhiAccessRequest.status == status_filter)
    rows = db.scalars(stmt.order_by(PhiAccessRequest.id.desc()).limit(limit)).all()
    return [to_phi_request_out(db, row) for row in rows]


@router.post("/{request_id}/decision", response_model=PhiRequestOut)
def decide_doctor_phi_request(
    request_id: int,
    payload: PhiDecisionRequest,
    doctor: Annotated[User, Depends(require_doctor)],
    db: Annotated[Session, Depends(get_db)],
) -> PhiRequestOut:
    """Approving doctor (can_approve=True) approves or rejects a pending PHI request."""
    req = db.get(PhiAccessRequest, request_id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PHI request not found"
        )

    if (
        get_active_assignment(
            db, doctor_id=doctor.id, patient_id=req.patient_id, require_approve=True
        )
        is None
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active can_approve assignment required for this patient",
        )

    return decide_phi_request(
        db,
        req=req,
        decider=doctor,
        approve=payload.approve,
        note=payload.note,
        duration_minutes=payload.duration_minutes,
    )


@router.post("/{request_id}/revoke", response_model=PhiRequestOut)
def revoke_doctor_phi_request(
    request_id: int,
    doctor: Annotated[User, Depends(require_doctor)],
    db: Annotated[Session, Depends(get_db)],
    payload: PhiRevokeRequest | None = None,
) -> PhiRequestOut:
    """Approving doctor (can_approve=True) revokes an active/pending PHI request."""
    req = db.get(PhiAccessRequest, request_id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PHI request not found"
        )

    if (
        get_active_assignment(
            db, doctor_id=doctor.id, patient_id=req.patient_id, require_approve=True
        )
        is None
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active can_approve assignment required for this patient",
        )

    return revoke_phi_request(
        db,
        req=req,
        actor=doctor,
        note=payload.note if payload else None,
    )

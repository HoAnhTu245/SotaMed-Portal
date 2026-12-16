"""Admin PHI break-glass governance and Zero-PHI scope inspection endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from src.auth.deps import audit, require_admin
from src.auth.models import AuditResult, PhiAccessRequest, PhiRequestStatus, User
from src.auth.phi_service import (
    create_phi_request,
    decide_phi_request,
    lazy_expire_phi_requests,
    revoke_phi_request,
    to_phi_request_out,
)
from src.auth.schemas import (
    ALLOWED_PHI_RESOURCES,
    PhiApproveRequest,
    PhiDecisionRequest,
    PhiRequestCreate,
    PhiRequestOut,
    PhiRevokeRequest,
    PhiScopeOut,
    PhiScopeResourceOut,
)
from src.db import as_utc, get_db, utcnow
from src.ehr import repository

router = APIRouter(tags=["admin-phi"])


@router.post("/phi-requests", response_model=PhiRequestOut, status_code=status.HTTP_201_CREATED)
def admin_create_phi_request(
    payload: PhiRequestCreate,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> PhiRequestOut:
    """Admin creates an emergency PHI scope request (requires approval)."""
    return create_phi_request(
        db,
        requester=admin,
        payload=payload,
        enforce_unassigned_for_doctor=False,
    )


@router.get("/phi-requests", response_model=list[PhiRequestOut])
def admin_list_phi_requests(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    q: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[PhiRequestOut]:
    """List pending and historical break-glass PHI requests (Zero-PHI metadata)."""
    lazy_expire_phi_requests(db)
    stmt = select(PhiAccessRequest)
    if status_filter:
        stmt = stmt.where(PhiAccessRequest.status == status_filter)
    if q and q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                PhiAccessRequest.incident_code.ilike(term),
                PhiAccessRequest.patient_id.ilike(term),
            )
        )
    rows = db.scalars(stmt.order_by(PhiAccessRequest.id.desc()).offset(offset).limit(limit)).all()
    return [to_phi_request_out(db, row) for row in rows]


@router.get("/phi-requests/{request_id}", response_model=PhiRequestOut)
def admin_get_phi_request(
    request_id: int,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> PhiRequestOut:
    """Get a single break-glass PHI request (lazily expiring if overdue)."""
    lazy_expire_phi_requests(db)
    req = db.get(PhiAccessRequest, request_id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PHI request not found"
        )
    return to_phi_request_out(db, req)


@router.post("/phi-requests/{request_id}/approve", response_model=PhiRequestOut)
def admin_approve_phi_request(
    request_id: int,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    payload: PhiApproveRequest | None = None,
) -> PhiRequestOut:
    """Admin approves a doctor's pending break-glass PHI request."""
    req = db.get(PhiAccessRequest, request_id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PHI request not found"
        )
    return decide_phi_request(
        db,
        req=req,
        decider=admin,
        approve=True,
        note=payload.note if payload else None,
        duration_minutes=payload.duration_minutes if payload else None,
    )


@router.post("/phi-requests/{request_id}/reject", response_model=PhiRequestOut)
def admin_reject_phi_request(
    request_id: int,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    payload: PhiRevokeRequest | None = None,
) -> PhiRequestOut:
    """Admin rejects a pending break-glass PHI request."""
    req = db.get(PhiAccessRequest, request_id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PHI request not found"
        )
    return decide_phi_request(
        db,
        req=req,
        decider=admin,
        approve=False,
        note=payload.note if payload else None,
    )


@router.post("/phi-requests/{request_id}/decision", response_model=PhiRequestOut)
def admin_decide_phi_request(
    request_id: int,
    payload: PhiDecisionRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> PhiRequestOut:
    """Admin approves or rejects a pending break-glass PHI request."""
    req = db.get(PhiAccessRequest, request_id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PHI request not found"
        )
    return decide_phi_request(
        db,
        req=req,
        decider=admin,
        approve=payload.approve,
        note=payload.note,
        duration_minutes=payload.duration_minutes,
    )


@router.post("/phi-requests/{request_id}/revoke", response_model=PhiRequestOut)
def admin_revoke_phi_request(
    request_id: int,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    payload: PhiRevokeRequest | None = None,
) -> PhiRequestOut:
    """Admin revokes a PENDING_APPROVAL or ACTIVE PHI request."""
    req = db.get(PhiAccessRequest, request_id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PHI request not found"
        )
    return revoke_phi_request(
        db,
        req=req,
        actor=admin,
        note=payload.note if payload else None,
    )


@router.get("/phi-requests/{request_id}/scope", response_model=PhiScopeOut)
def admin_get_phi_scope(
    request_id: int,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    resource_type: str | None = None,
) -> PhiScopeOut:
    """Read-only Zero-PHI metadata scope for an ACTIVE request (excludes raw JSON)."""
    lazy_expire_phi_requests(db)
    req = db.get(PhiAccessRequest, request_id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PHI request not found"
        )

    if req.requester_id != admin.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the requester may inspect this PHI scope",
        )

    now = utcnow()
    exp = as_utc(req.expires_at)
    if (
        req.status != PhiRequestStatus.ACTIVE.value
        or req.revoked_at is not None
        or (exp is not None and exp <= now)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="PHI request is not active",
        )

    allowed_types = [t for t in (req.resources_csv or "").split(",") if t]
    if resource_type:
        if resource_type not in ALLOWED_PHI_RESOURCES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Unsupported FHIR resource type",
            )
        if resource_type not in allowed_types:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Resource type is outside approved PHI scope",
            )
        target_types = [resource_type]
    else:
        target_types = allowed_types

    latest_rows = repository.list_latest_resources(
        db,
        patient_id=req.patient_id,
        resource_type=resource_type,
        exclude_subject_mismatch=True,
        limit=500,
        offset=0,
    )
    scoped_rows = [row for row in latest_rows if row.resource_type in target_types]

    audit(
        db,
        user_id=admin.id,
        action="PHI_ACCESS",
        result=AuditResult.SUCCESS.value,
        patient_id=req.patient_id,
        resource=f"phi_request/{req.id}/scope",
        detail=f"request_id={req.id};types={','.join(sorted(target_types))}",
    )

    return PhiScopeOut(
        request_id=req.id,
        patient_id=req.patient_id,
        status=req.status,
        expires_at=exp,
        resources=[
            PhiScopeResourceOut(
                resource_type=row.resource_type,
                resource_id=row.resource_id,
                version_id=row.version_id,
                encounter_id=row.encounter_id,
                effective_at=as_utc(row.effective_at),
                status=row.status,
                code_system=row.code_system,
                code=row.code,
                code_text=row.code_text,
                last_updated=as_utc(row.last_updated),
            )
            for row in scoped_rows
        ],
    )

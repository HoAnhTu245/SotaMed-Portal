"""Admin user management, patient options, and doctor-patient assignment endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session, joinedload

from src.auth.deps import audit, get_active_assignment, require_admin
from src.auth.models import (
    AuditLog,
    AuditResult,
    DoctorPatient,
    Role,
    RoleCode,
    User,
)
from src.auth.schemas import (
    AdminAssignmentUpdate,
    AdminPatientDoctorOption,
    AdminPatientOptionOut,
    AssignmentCreate,
    AssignmentOut,
    UserCreate,
    UserOut,
    UserStatusUpdate,
)
from src.auth.security import hash_password
from src.db import as_utc, get_db, utcnow
from src.ehr.models import Patient

router = APIRouter(tags=["admin-users"])


def _to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role=user.role.code if user.role else "",
        practitioner_id=user.practitioner_id,
        is_active=user.is_active,
    )


def _to_assignment_out(db: Session, row: DoctorPatient) -> AssignmentOut:
    doctor = db.get(User, row.doctor_id)
    now = utcnow()
    exp = as_utc(row.expires_at)
    is_active = row.revoked_at is None and (exp is None or exp > now)
    return AssignmentOut(
        id=row.id,
        doctor_id=row.doctor_id,
        doctor_username=doctor.username if doctor else None,
        doctor_full_name=doctor.full_name if doctor else None,
        patient_id=row.patient_id,
        can_approve=bool(row.can_approve),
        reason=row.reason,
        granted_by=row.granted_by,
        granted_at=as_utc(row.granted_at) or now,
        expires_at=exp,
        revoked_at=as_utc(row.revoked_at),
        is_active=is_active,
    )


def _check_four_eyes_approver(
    db: Session,
    *,
    admin: User,
    doctor_id: int,
    patient_id: str,
) -> None:
    """Block an admin from granting can_approve=True to a doctor they created."""
    created_by_same_admin = db.scalar(
        select(AuditLog).where(
            AuditLog.user_id == admin.id,
            AuditLog.action == "CREATE_USER",
            AuditLog.result == AuditResult.SUCCESS.value,
            AuditLog.resource == f"user/{doctor_id}",
        )
    )
    if created_by_same_admin is not None:
        audit(
            db,
            user_id=admin.id,
            action="ACCESS_DENIED",
            result=AuditResult.DENIED.value,
            patient_id=patient_id,
            resource=f"user/{doctor_id}",
            detail="reason=self_created_can_approve",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Four-eyes rule: admin cannot grant can_approve to a self-created doctor",
        )


@router.get("/users", response_model=list[UserOut])
def list_users(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    q: str | None = None,
    role: str | None = None,
    is_active: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[UserOut]:
    """List users with optional search, role, and active filters."""
    stmt = select(User).options(joinedload(User.role)).join(Role, User.role_id == Role.id)
    if role:
        stmt = stmt.where(Role.code == role.upper())
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if q and q.strip():
        raw_q = q.strip()
        pattern = f"%{raw_q}%"
        conditions = [
            User.username.ilike(pattern),
            User.full_name.ilike(pattern),
            User.practitioner_id.ilike(pattern),
        ]
        upper_q = raw_q.upper()
        if upper_q.startswith("USR-") and upper_q[4:].isdigit():
            conditions.append(User.id == int(upper_q[4:]))
        stmt = stmt.where(or_(*conditions))

    rows = db.scalars(stmt.order_by(User.id.asc()).offset(offset).limit(limit)).all()
    return [_to_user_out(user) for user in rows]


@router.get("/users/{user_id}", response_model=UserOut)
def get_user(
    user_id: int,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> UserOut:
    """Get a single user by ID."""
    user = db.scalar(select(User).options(joinedload(User.role)).where(User.id == user_id))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return _to_user_out(user)


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> UserOut:
    """Create a new DOCTOR or ADMIN user account."""
    existing = db.scalar(select(User).where(User.username == payload.username))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists")

    role_obj = db.scalar(select(Role).where(Role.code == payload.role))
    if role_obj is None:
        role_obj = Role(code=payload.role)
        db.add(role_obj)
        db.flush()

    new_user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role_id=role_obj.id,
        practitioner_id=payload.practitioner_id.strip() if payload.practitioner_id else None,
        is_active=True,
        token_version=0,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    new_user = db.scalar(
        select(User).options(joinedload(User.role)).where(User.id == new_user.id)
    )
    assert new_user is not None

    audit(
        db,
        user_id=admin.id,
        action="CREATE_USER",
        result=AuditResult.SUCCESS.value,
        resource=f"user/{new_user.id}",
        detail=f"role={payload.role}",
    )
    return _to_user_out(new_user)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user_status_or_role(
    user_id: int,
    payload: UserStatusUpdate,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> UserOut:
    """Activate/deactivate a user or update their role (revoking active JWTs)."""
    target = db.scalar(select(User).options(joinedload(User.role)).where(User.id == user_id))
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if target.id == admin.id:
        if payload.is_active is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot deactivate your own account",
            )
        if payload.role is not None and payload.role != RoleCode.ADMIN.value:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot demote your own ADMIN role",
            )

    current_role = target.role.code if target.role else ""
    removing_admin = (
        current_role == RoleCode.ADMIN.value
        and target.is_active
        and (
            payload.is_active is False
            or (payload.role is not None and payload.role != RoleCode.ADMIN.value)
        )
    )
    if removing_admin:
        other_active_admins = db.scalars(
            select(User)
            .join(Role, User.role_id == Role.id)
            .where(
                Role.code == RoleCode.ADMIN.value,
                User.is_active.is_(True),
                User.id != target.id,
            )
        ).all()
        if len(other_active_admins) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot deactivate or demote the sole active admin",
            )

    invalidate_tokens = False
    if payload.is_active is not None and payload.is_active != target.is_active:
        target.is_active = payload.is_active
        if not target.is_active:
            invalidate_tokens = True

    if payload.role is not None and payload.role != current_role:
        new_role = db.scalar(select(Role).where(Role.code == payload.role))
        if new_role is None:
            new_role = Role(code=payload.role)
            db.add(new_role)
            db.flush()
        target.role_id = new_role.id
        invalidate_tokens = True

    if invalidate_tokens:
        target.token_version += 1

    db.commit()
    target = db.scalar(select(User).options(joinedload(User.role)).where(User.id == target.id))
    assert target is not None
    final_role = target.role.code if target.role else ""

    audit(
        db,
        user_id=admin.id,
        action="UPDATE_USER_STATUS",
        result=AuditResult.SUCCESS.value,
        resource=f"user/{target.id}",
        detail=f"status={'active' if target.is_active else 'inactive'};role={final_role}",
    )
    return _to_user_out(target)


@router.post("/users/{user_id}/revoke-sessions", response_model=UserOut)
def revoke_user_sessions(
    user_id: int,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> UserOut:
    """Force-revoke all issued JWTs for a user by incrementing token_version."""
    target = db.scalar(select(User).options(joinedload(User.role)).where(User.id == user_id))
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    target.token_version += 1
    db.commit()
    db.refresh(target)

    audit(
        db,
        user_id=admin.id,
        action="REVOKE_USER_SESSIONS",
        result=AuditResult.SUCCESS.value,
        resource=f"user/{target.id}",
        detail=f"status={'active' if target.is_active else 'inactive'}",
    )
    return _to_user_out(target)


@router.get("/patient-options", response_model=list[AdminPatientOptionOut])
def list_patient_options(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    q: str | None = None,
) -> list[AdminPatientOptionOut]:
    """Return Zero-PHI patient IDs paired with active assigned doctors."""
    stmt = select(Patient.id).order_by(Patient.id.asc())
    if q and q.strip():
        stmt = stmt.where(Patient.id.ilike(f"%{q.strip()}%"))
    patient_ids = list(db.scalars(stmt).all())
    if not patient_ids:
        return []

    now = utcnow()
    assignments = db.scalars(
        select(DoctorPatient).where(
            DoctorPatient.patient_id.in_(patient_ids),
            DoctorPatient.revoked_at.is_(None),
        )
    ).all()
    doctor_ids = {row.doctor_id for row in assignments}
    doctors_by_id: dict[int, User] = {}
    if doctor_ids:
        for doc in db.scalars(select(User).where(User.id.in_(doctor_ids))).all():
            doctors_by_id[doc.id] = doc

    grouped: dict[str, list[AdminPatientDoctorOption]] = {pid: [] for pid in patient_ids}
    for row in assignments:
        exp = as_utc(row.expires_at)
        if exp is not None and exp <= now:
            continue
        doc = doctors_by_id.get(row.doctor_id)
        if doc is None or not doc.is_active:
            continue
        grouped[row.patient_id].append(
            AdminPatientDoctorOption(
                doctor_id=doc.id,
                username=doc.username,
                full_name=doc.full_name,
                can_approve=bool(row.can_approve),
                expires_at=exp,
            )
        )

    return [
        AdminPatientOptionOut(patient_id=pid, active_doctors=grouped[pid])
        for pid in patient_ids
    ]


@router.get("/assignments", response_model=list[AssignmentOut])
def list_assignments(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    doctor_id: int | None = None,
    patient_id: str | None = None,
    active_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AssignmentOut]:
    """List doctor-patient assignments ordered newest first."""
    stmt = select(DoctorPatient)
    if doctor_id is not None:
        stmt = stmt.where(DoctorPatient.doctor_id == doctor_id)
    if patient_id:
        stmt = stmt.where(DoctorPatient.patient_id == patient_id)
    if active_only:
        now = utcnow()
        stmt = stmt.where(
            DoctorPatient.revoked_at.is_(None),
            or_(DoctorPatient.expires_at.is_(None), DoctorPatient.expires_at > now),
        )
    rows = db.scalars(stmt.order_by(DoctorPatient.id.desc()).offset(offset).limit(limit)).all()
    return [_to_assignment_out(db, row) for row in rows]


@router.post("/assignments", response_model=AssignmentOut, status_code=status.HTTP_201_CREATED)
def create_assignment(
    payload: AssignmentCreate,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AssignmentOut:
    """Create a doctor-patient assignment enforcing four-eyes approval and uniqueness."""
    doctor = db.scalar(
        select(User).options(joinedload(User.role)).where(User.id == payload.doctor_id)
    )
    if (
        doctor is None
        or not doctor.is_active
        or (doctor.role.code if doctor.role else "") != RoleCode.DOCTOR.value
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target user must be an active DOCTOR",
        )

    patient = db.get(Patient, payload.patient_id)
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown patient_id"
        )

    now = utcnow()
    exp = as_utc(payload.expires_at)
    if exp is not None and exp <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="expires_at must be in the future",
        )

    if (
        get_active_assignment(db, doctor_id=doctor.id, patient_id=patient.id)
        is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Doctor already has an active assignment for this patient",
        )

    if payload.can_approve:
        _check_four_eyes_approver(
            db, admin=admin, doctor_id=doctor.id, patient_id=patient.id
        )

    assignment = DoctorPatient(
        doctor_id=doctor.id,
        patient_id=patient.id,
        can_approve=payload.can_approve,
        reason=payload.reason.strip(),
        granted_by=admin.id,
        granted_at=now,
        expires_at=exp,
        revoked_at=None,
    )
    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    audit(
        db,
        user_id=admin.id,
        action="GRANT_ACCESS",
        result=AuditResult.SUCCESS.value,
        patient_id=patient.id,
        resource=f"assignment/{assignment.id}",
        detail=f"target={doctor.id};status={'approver' if payload.can_approve else 'standard'}",
    )
    return _to_assignment_out(db, assignment)


@router.patch("/assignments/{assignment_id}", response_model=AssignmentOut)
def update_assignment(
    assignment_id: int,
    payload: AdminAssignmentUpdate,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AssignmentOut:
    """Atomically update an active assignment's can_approve, reason, or expires_at."""
    if (
        payload.can_approve is None
        and payload.reason is None
        and payload.expires_at is None
        and not payload.clear_expires_at
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Empty assignment update payload",
        )

    now = utcnow()
    new_exp = as_utc(payload.expires_at)
    if new_exp is not None and new_exp <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="expires_at must be in the future",
        )

    existing = db.get(DoctorPatient, assignment_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found"
        )

    if payload.can_approve is True:
        _check_four_eyes_approver(
            db,
            admin=admin,
            doctor_id=existing.doctor_id,
            patient_id=existing.patient_id,
        )

    values: dict[str, object] = {}
    if payload.can_approve is not None:
        values["can_approve"] = payload.can_approve
    if payload.reason is not None:
        values["reason"] = payload.reason.strip()
    if payload.clear_expires_at:
        values["expires_at"] = None
    elif new_exp is not None:
        values["expires_at"] = new_exp

    stmt = (
        update(DoctorPatient)
        .where(
            and_(
                DoctorPatient.id == assignment_id,
                DoctorPatient.revoked_at.is_(None),
                or_(DoctorPatient.expires_at.is_(None), DoctorPatient.expires_at > now),
            )
        )
        .values(**values)
        .returning(DoctorPatient.id)
    )
    updated_id = db.execute(stmt).scalar_one_or_none()
    if updated_id is None:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Assignment is already revoked or expired",
        )

    db.commit()
    db.expire_all()
    updated = db.get(DoctorPatient, assignment_id)
    assert updated is not None

    role_flag = "approver" if updated.can_approve else "standard"
    audit(
        db,
        user_id=admin.id,
        action="UPDATE_ASSIGNMENT",
        result=AuditResult.SUCCESS.value,
        patient_id=updated.patient_id,
        resource=f"assignment/{updated.id}",
        detail=f"target={updated.doctor_id};status={role_flag}",
    )
    return _to_assignment_out(db, updated)


@router.delete("/assignments/{assignment_id}", response_model=AssignmentOut)
def revoke_assignment(
    assignment_id: int,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AssignmentOut:
    """Revoke an active doctor-patient assignment."""
    existing = db.get(DoctorPatient, assignment_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found"
        )
    if existing.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Assignment already revoked"
        )

    existing.revoked_at = utcnow()
    db.commit()
    db.refresh(existing)

    audit(
        db,
        user_id=admin.id,
        action="REVOKE_ACCESS",
        result=AuditResult.SUCCESS.value,
        patient_id=existing.patient_id,
        resource=f"assignment/{existing.id}",
        detail=f"target={existing.doctor_id};status=revoked",
    )
    return _to_assignment_out(db, existing)

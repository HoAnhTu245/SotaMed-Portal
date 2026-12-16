"""FastAPI dependencies for JWT auth, RBAC, patient access, locking, and Zero-PHI audit."""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable
from datetime import timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, text
from sqlalchemy.orm import Session, joinedload

from src.auth.models import (
    AuditLog,
    AuditResult,
    DoctorPatient,
    PhiAccessRequest,
    PhiRequestStatus,
    RoleCode,
    User,
)
from src.auth.security import decode_access_token
from src.db import as_utc, get_db, utcnow

bearer_scheme = HTTPBearer(auto_error=False)

_SQLITE_USER_LOCK = threading.RLock()

_ACCESS_ACTIONS: frozenset[str] = frozenset(
    {"VIEW_PATIENT", "VIEW_SUMMARY", "VIEW_DOCUMENT", "PHI_ACCESS"}
)
_DEDUP_WINDOWS_SECONDS: dict[str, int] = {
    "PHI_ACCESS": 120,
    "VIEW_PATIENT": 30,
    "VIEW_RECORDS": 30,
    "VIEW_SUMMARY": 30,
}


def lock_user_events(session: Session, user_id: int) -> None:
    """Serialize per-user audit/telemetry checks within a transaction."""
    bind = session.get_bind()
    dialect_name = bind.dialect.name if bind is not None else ""
    if dialect_name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(3501, :uid)"), {"uid": user_id})
    elif dialect_name == "sqlite":
        with _SQLITE_USER_LOCK:
            session.execute(
                text("UPDATE users SET token_version = token_version WHERE id = :uid"),
                {"uid": user_id},
            )


def _compute_read_key(
    user_id: int | None, action: str, patient_id: str | None, detail: str | None
) -> str:
    raw = f"{user_id or ''}|{action}|{patient_id or ''}|{detail or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def audit(
    db: Session,
    *,
    user_id: int | None,
    action: str,
    result: str,
    patient_id: str | None = None,
    resource: str | None = None,
    detail: str | None = None,
    commit: bool = True,
) -> AuditLog | None:
    """Append a Zero-PHI audit event with read deduplication and anomaly burst detection."""
    now = utcnow()
    if user_id is not None:
        lock_user_events(db, user_id)

    # 1. Read deduplication for SUCCESS read actions
    dedup_seconds = _DEDUP_WINDOWS_SECONDS.get(action)
    read_key = _compute_read_key(user_id, action, patient_id, detail)
    if dedup_seconds and result == AuditResult.SUCCESS.value and user_id is not None:
        cutoff = now - timedelta(seconds=dedup_seconds)
        recent_rows = db.scalars(
            select(AuditLog)
            .where(
                AuditLog.user_id == user_id,
                AuditLog.action == action,
                AuditLog.result == AuditResult.SUCCESS.value,
                AuditLog.patient_id == patient_id,
                AuditLog.ts >= cutoff,
            )
            .order_by(AuditLog.ts.desc())
        ).all()
        for existing in recent_rows:
            if existing.detail == detail or (
                existing.detail and f"read_key={read_key}" in existing.detail
            ):
                return None

    # 2. Burst detection on _ACCESS_ACTIONS within rolling 60s window
    final_detail = detail
    if action in _ACCESS_ACTIONS and user_id is not None:
        window_start = now - timedelta(seconds=60)
        recent_accesses = db.scalars(
            select(AuditLog).where(
                AuditLog.user_id == user_id,
                AuditLog.action.in_(_ACCESS_ACTIONS),
                AuditLog.ts >= window_start,
            )
        ).all()
        distinct_patients = {row.patient_id for row in recent_accesses if row.patient_id}
        if patient_id:
            distinct_patients.add(patient_id)
        access_count = len(recent_accesses) + 1
        patient_count = len(distinct_patients)
        if patient_count > 10 or access_count > 20:
            parts = ["flag=ANOMALY_BURST", f"patients={patient_count}", f"accesses={access_count}"]
            if detail:
                for token in detail.split(";"):
                    if token.startswith(("doc_type=", "request_id=", "types=")):
                        parts.append(token)
            if dedup_seconds:
                parts.append(f"read_key={read_key}")
            final_detail = ";".join(parts)

    entry = AuditLog(
        ts=now,
        user_id=user_id,
        action=action[:50],
        result=result[:20],
        patient_id=patient_id[:50] if patient_id else None,
        resource=resource[:255] if resource else None,
        detail=final_detail[:255] if final_detail else None,
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    else:
        db.flush()
    return entry


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Validate Bearer JWT, active status, and token_version."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
        token_ver = int(payload["ver"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = db.scalar(select(User).options(joinedload(User.role)).where(User.id == user_id))
    if user is None or not user.is_active or user.token_version != token_ver:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_role(*allowed_roles: str) -> Callable[[CurrentUser], User]:
    """Return a FastAPI dependency enforcing that the user holds one of allowed_roles."""

    def _dependency(user: CurrentUser) -> User:
        role_code = user.role.code if user.role else None
        if role_code not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return user

    return _dependency


require_admin = require_role(RoleCode.ADMIN.value)
require_doctor = require_role(RoleCode.DOCTOR.value)


def get_active_assignment(
    db: Session,
    *,
    doctor_id: int,
    patient_id: str,
    require_approve: bool = False,
) -> DoctorPatient | None:
    """Return active non-revoked, non-expired DoctorPatient assignment if present."""
    now = utcnow()
    stmt = select(DoctorPatient).where(
        DoctorPatient.doctor_id == doctor_id,
        DoctorPatient.patient_id == patient_id,
        DoctorPatient.revoked_at.is_(None),
    )
    if require_approve:
        stmt = stmt.where(DoctorPatient.can_approve.is_(True))

    assignments = db.scalars(stmt).all()
    for assignment in assignments:
        expires_at = as_utc(assignment.expires_at)
        if expires_at is None or expires_at > now:
            return assignment
    return None


def get_active_break_glass(
    db: Session,
    *,
    user_id: int,
    patient_id: str,
) -> PhiAccessRequest | None:
    """Return active approved, non-revoked, non-expired PhiAccessRequest if present."""
    now = utcnow()
    requests = db.scalars(
        select(PhiAccessRequest).where(
            PhiAccessRequest.requester_id == user_id,
            PhiAccessRequest.patient_id == patient_id,
            PhiAccessRequest.status == PhiRequestStatus.ACTIVE.value,
            PhiAccessRequest.revoked_at.is_(None),
        )
    ).all()
    for req in requests:
        expires_at = as_utc(req.expires_at)
        if expires_at is None or expires_at > now:
            return req
    return None


def check_patient_access(
    db: Session,
    *,
    user: User,
    patient_id: str,
    allow_break_glass: bool = True,
) -> bool:
    """Return True if doctor has an active assignment or approved break-glass access."""
    if get_active_assignment(db, doctor_id=user.id, patient_id=patient_id) is not None:
        return True
    if allow_break_glass:
        return get_active_break_glass(db, user_id=user.id, patient_id=patient_id) is not None
    return False


def require_patient_access(
    patient_id: str,
    user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Enforce DOCTOR role and active assignment / break-glass for {patient_id}."""
    role_code = user.role.code if user.role else None
    if role_code != RoleCode.DOCTOR.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        )

    if not check_patient_access(db, user=user, patient_id=patient_id):
        audit(
            db,
            user_id=user.id,
            action="ACCESS_DENIED",
            result=AuditResult.DENIED.value,
            patient_id=patient_id,
            detail="reason=no_active_assignment",
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient not found",
        )
    return user

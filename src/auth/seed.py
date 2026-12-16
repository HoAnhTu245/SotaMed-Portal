"""Idempotent seed helpers for roles, demo users, and doctor-patient assignments."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth.models import DoctorPatient, Role, RoleCode, User
from src.auth.security import hash_password
from src.config import get_settings
from src.db import utcnow

DEMO_USERS: tuple[dict[str, str | None], ...] = (
    {
        "username": "admin",
        "full_name": "Quản trị viên",
        "role": RoleCode.ADMIN.value,
        "practitioner_id": None,
    },
    {
        "username": "bs.hang",
        "full_name": "BS. Hằng",
        "role": RoleCode.DOCTOR.value,
        "practitioner_id": "pr-hang",
    },
    {
        "username": "bs.trang",
        "full_name": "BS. Trang",
        "role": RoleCode.DOCTOR.value,
        "practitioner_id": "pr-trang",
    },
    {
        "username": "bs.duc",
        "full_name": "BS. Đức",
        "role": RoleCode.DOCTOR.value,
        "practitioner_id": "pr-duc",
    },
)

ALL_PATIENT_IDS: tuple[str, ...] = tuple(f"SYN-{i:03d}" for i in range(1, 11))


def seed_roles_and_users(db: Session) -> dict[str, User]:
    """Idempotently create ADMIN/DOCTOR roles and demo user accounts."""
    roles_by_code: dict[str, Role] = {}
    for code in (RoleCode.ADMIN.value, RoleCode.DOCTOR.value):
        role = db.scalar(select(Role).where(Role.code == code))
        if role is None:
            role = Role(code=code)
            db.add(role)
            db.flush()
        roles_by_code[code] = role

    password = get_settings().SEED_PASSWORD
    pw_hash = hash_password(password)

    users_by_name: dict[str, User] = {}
    for spec in DEMO_USERS:
        username = str(spec["username"])
        user = db.scalar(select(User).where(User.username == username))
        if user is None:
            user = User(
                username=username,
                password_hash=pw_hash,
                full_name=str(spec["full_name"]),
                role_id=roles_by_code[str(spec["role"])].id,
                practitioner_id=spec["practitioner_id"],
                is_active=True,
                token_version=0,
            )
            db.add(user)
            db.flush()
        users_by_name[username] = user

    return users_by_name


def _ensure_assignment(
    db: Session,
    *,
    doctor_id: int,
    patient_id: str,
    can_approve: bool,
    reason: str,
    granted_by: int | None,
    expires_at=None,
) -> None:
    """Create assignment if an equivalent active (or matching expired) row does not exist."""
    existing = db.scalar(
        select(DoctorPatient).where(
            DoctorPatient.doctor_id == doctor_id,
            DoctorPatient.patient_id == patient_id,
            DoctorPatient.reason == reason,
        )
    )
    if existing is not None:
        return

    db.add(
        DoctorPatient(
            doctor_id=doctor_id,
            patient_id=patient_id,
            can_approve=can_approve,
            reason=reason,
            granted_by=granted_by,
            granted_at=utcnow(),
            expires_at=expires_at,
            revoked_at=None,
        )
    )


def seed_assignments(db: Session, users_by_name: dict[str, User]) -> None:
    """Idempotently seed doctor-patient assignments per docs/ARCHITECTURE.md."""
    admin = users_by_name["admin"]
    bs_hang = users_by_name["bs.hang"]
    bs_trang = users_by_name["bs.trang"]
    bs_duc = users_by_name["bs.duc"]

    # bs.hang: assigned all SYN-001..SYN-010 with can_approve=True
    for pid in ALL_PATIENT_IDS:
        _ensure_assignment(
            db,
            doctor_id=bs_hang.id,
            patient_id=pid,
            can_approve=True,
            reason="Phân công điều trị chính (SotaMed seed)",
            granted_by=admin.id,
        )

    # bs.trang: assigned SYN-004..SYN-008 with can_approve=True
    for i in range(4, 9):
        _ensure_assignment(
            db,
            doctor_id=bs_trang.id,
            patient_id=f"SYN-{i:03d}",
            can_approve=True,
            reason="Phân công theo dõi ngoại trú (SotaMed seed)",
            granted_by=admin.id,
        )

    # bs.duc: assigned SYN-009..SYN-010 with can_approve=False
    for i in (9, 10):
        _ensure_assignment(
            db,
            doctor_id=bs_duc.id,
            patient_id=f"SYN-{i:03d}",
            can_approve=False,
            reason="Phân công bác sĩ điều trị (SotaMed seed)",
            granted_by=admin.id,
        )

    # Expired assignment example for bs.duc on SYN-001 (verifies expiration guard)
    _ensure_assignment(
        db,
        doctor_id=bs_duc.id,
        patient_id="SYN-001",
        can_approve=False,
        reason="Phân công tạm thời đã hết hạn (SotaMed seed)",
        granted_by=admin.id,
        expires_at=utcnow() - timedelta(days=1),
    )
    db.flush()

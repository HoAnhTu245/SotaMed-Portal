"""Tests for Zero-PHI audit logging, read deduplication, and ANOMALY_BURST detection."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth.deps import audit
from src.auth.models import AuditLog, AuditResult, User


def test_audit_dedup_and_zero_phi(db_session: Session) -> None:
    bs_hang = db_session.scalar(select(User).where(User.username == "bs.hang"))
    assert bs_hang is not None

    first = audit(
        db_session,
        user_id=bs_hang.id,
        action="VIEW_PATIENT",
        result=AuditResult.SUCCESS.value,
        patient_id="SYN-001",
        detail="source=list",
    )
    assert first is not None

    # Duplicate within 30s is suppressed
    duplicate = audit(
        db_session,
        user_id=bs_hang.id,
        action="VIEW_PATIENT",
        result=AuditResult.SUCCESS.value,
        patient_id="SYN-001",
        detail="source=list",
    )
    assert duplicate is None

    # Different patient is recorded
    second = audit(
        db_session,
        user_id=bs_hang.id,
        action="VIEW_PATIENT",
        result=AuditResult.SUCCESS.value,
        patient_id="SYN-002",
        detail="source=list",
    )
    assert second is not None

    # Zero-PHI check: no Vietnamese patient names or BHYT IDs in audit_log
    all_logs = db_session.scalars(select(AuditLog)).all()
    for row in all_logs:
        combined = f"{row.action}|{row.resource or ''}|{row.detail or ''}"
        assert "Trần Văn Hùng" not in combined
        assert "GD4360112300011" not in combined


def test_audit_anomaly_burst_detection(db_session: Session) -> None:
    bs_hang = db_session.scalar(select(User).where(User.username == "bs.hang"))
    assert bs_hang is not None

    # Access 10 distinct patients first (threshold is > 10 distinct patients in 60s)
    for i in range(1, 11):
        entry = audit(
            db_session,
            user_id=bs_hang.id,
            action="VIEW_SUMMARY",
            result=AuditResult.SUCCESS.value,
            patient_id=f"SYN-{i:03d}",
            detail="mode=overview",
        )
        assert entry is not None
        assert "ANOMALY_BURST" not in (entry.detail or "")

    # 11th distinct patient within 60s triggers ANOMALY_BURST
    burst_entry = audit(
        db_session,
        user_id=bs_hang.id,
        action="VIEW_SUMMARY",
        result=AuditResult.SUCCESS.value,
        patient_id="SYN-011",
        detail="mode=overview",
    )
    assert burst_entry is not None
    assert burst_entry.detail is not None
    assert "flag=ANOMALY_BURST" in burst_entry.detail
    assert "patients=11" in burst_entry.detail

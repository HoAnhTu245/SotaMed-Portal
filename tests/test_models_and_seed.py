"""Tests for all 16 SQLAlchemy ORM tables, append-only triggers, and idempotent seeding."""

from __future__ import annotations

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from src.auth.deps import get_active_assignment
from src.auth.models import AiJob, AuditLog, AuditResult, Role, User
from src.db import get_engine
from src.ehr.models import FhirResource, Patient
from src.seed import seed_all

EXPECTED_TABLES = {
    "roles",
    "users",
    "doctor_patient",
    "audit_log",
    "usage_telemetry",
    "phi_access_requests",
    "ai_jobs",
    "patient_summaries",
    "ehr_ingest_runs",
    "patients",
    "fhir_resources",
    "documents",
    "document_sources",
    "summary_llm_cache",
    "assistant_exchanges",
    "assistant_blocks",
    "external_rx_scans",
    "external_rx",
}


def test_all_tables_created(isolated_db) -> None:
    inspector = inspect(get_engine())
    tables = set(inspector.get_table_names())
    assert EXPECTED_TABLES.issubset(tables)


def test_idempotent_seed_data(db_session: Session) -> None:
    # Run seed_all a second time to verify idempotency
    second_result = seed_all(db_session)
    assert second_result["patients_created"] == 0

    roles = db_session.scalars(select(Role)).all()
    assert {r.code for r in roles} == {"ADMIN", "DOCTOR"}

    users = db_session.scalars(select(User)).all()
    assert {u.username for u in users} == {"admin", "bs.hang", "bs.trang", "bs.duc"}

    patients = db_session.scalars(select(Patient).order_by(Patient.id)).all()
    assert [p.id for p in patients] == [f"SYN-{i:03d}" for i in range(1, 11)]

    ai_jobs = db_session.scalars(select(AiJob)).all()
    assert len(ai_jobs) == 6

    bs_hang = db_session.scalar(select(User).where(User.username == "bs.hang"))
    bs_trang = db_session.scalar(select(User).where(User.username == "bs.trang"))
    bs_duc = db_session.scalar(select(User).where(User.username == "bs.duc"))
    assert bs_hang is not None and bs_trang is not None and bs_duc is not None

    # bs.hang: all 10 patients, can_approve=True
    for pid in [f"SYN-{i:03d}" for i in range(1, 11)]:
        assert get_active_assignment(
            db_session, doctor_id=bs_hang.id, patient_id=pid, require_approve=True
        )

    # bs.trang: SYN-004..SYN-008, can_approve=True
    assert get_active_assignment(
        db_session, doctor_id=bs_trang.id, patient_id="SYN-004", require_approve=True
    )
    assert get_active_assignment(db_session, doctor_id=bs_trang.id, patient_id="SYN-001") is None

    # bs.duc: SYN-009..SYN-010, can_approve=False; SYN-001 expired
    assert get_active_assignment(db_session, doctor_id=bs_duc.id, patient_id="SYN-009") is not None
    assert (
        get_active_assignment(
            db_session, doctor_id=bs_duc.id, patient_id="SYN-009", require_approve=True
        )
        is None
    )
    assert get_active_assignment(db_session, doctor_id=bs_duc.id, patient_id="SYN-001") is None


def test_append_only_triggers_block_mutation(db_session: Session) -> None:
    log_row = AuditLog(
        user_id=None,
        action="TEST_IMMUTABLE",
        result=AuditResult.SUCCESS.value,
    )
    db_session.add(log_row)
    db_session.commit()

    log_row.detail = "tampered"
    with pytest.raises(DBAPIError, match="append-only"):
        db_session.commit()
    db_session.rollback()

    db_session.delete(log_row)
    with pytest.raises(DBAPIError, match="append-only"):
        db_session.commit()
    db_session.rollback()

    fhir_row = db_session.scalar(select(FhirResource).where(FhirResource.patient_id == "SYN-001"))
    assert fhir_row is not None
    fhir_row.status = "tampered"
    with pytest.raises(DBAPIError, match="append-only"):
        db_session.commit()
    db_session.rollback()

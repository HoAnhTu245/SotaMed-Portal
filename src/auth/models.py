"""ORM models for Auth, RBAC, Audit Log, Telemetry, PHI Requests, AI Jobs, and Summaries."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    DDL,
    Boolean,
    ForeignKey,
    Integer,
    String,
    Text,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db import Base, utcnow


class RoleCode(StrEnum):
    DOCTOR = "DOCTOR"
    ADMIN = "ADMIN"


class AuditResult(StrEnum):
    SUCCESS = "SUCCESS"
    DENIED = "DENIED"
    FAIL = "FAIL"


class PhiRequestStatus(StrEnum):
    PENDING_APPROVAL = "PENDING_APPROVAL"
    ACTIVE = "ACTIVE"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class AiJobType(StrEnum):
    SUMMARY_GENERATION = "SUMMARY_GENERATION"
    ASSISTANT_CHAT = "ASSISTANT_CHAT"
    EXTERNAL_RX_OCR = "EXTERNAL_RX_OCR"


class AiJobStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class HitlStatus(StrEnum):
    NOT_APPLICABLE = "NOT_APPLICABLE"
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED = "APPROVED"


class SummaryStatus(StrEnum):
    DRAFT = "DRAFT"
    CONFIRMED = "CONFIRMED"


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)

    users: Mapped[list[User]] = relationship("User", back_populates="role")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(100), nullable=False)
    full_name: Mapped[str] = mapped_column(String(100), nullable=False)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), nullable=False)
    practitioner_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)

    role: Mapped[Role] = relationship("Role", back_populates="users")


class DoctorPatient(Base):
    __tablename__ = "doctor_patient"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), nullable=False)
    can_approve: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    granted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    granted_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(default=utcnow, index=True, nullable=False)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    result: Mapped[str] = mapped_column(String(20), nullable=False)
    patient_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    resource: Mapped[str | None] = mapped_column(String(255), nullable=True)
    detail: Mapped[str | None] = mapped_column(String(255), nullable=True)


class UsageTelemetry(Base):
    __tablename__ = "usage_telemetry"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(default=utcnow, index=True, nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    view_session_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    event_name: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    flag: Mapped[str] = mapped_column(String(32), default="NORMAL", nullable=False)
    result: Mapped[str] = mapped_column(String(20), default="SUCCESS", nullable=False)
    patient_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resource: Mapped[str | None] = mapped_column(String(120), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    time_to_confirm_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_open_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source_duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    block_clicks_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    missing_pdf_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)


class PhiAccessRequest(Base):
    __tablename__ = "phi_access_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_code: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True, nullable=False)
    requester_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    resources_csv: Mapped[str] = mapped_column(String(255), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), index=True, default=PhiRequestStatus.PENDING_APPROVAL.value, nullable=False
    )
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class AiJob(Base):
    __tablename__ = "ai_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_type: Mapped[str] = mapped_column(
        String(50), default=AiJobType.SUMMARY_GENERATION.value, nullable=False
    )
    patient_id: Mapped[str | None] = mapped_column(
        ForeignKey("patients.id"), index=True, nullable=True
    )
    requested_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), index=True, nullable=True
    )
    parent_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_jobs.id"), index=True, nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20), index=True, default=AiJobStatus.PENDING.value, nullable=False
    )
    pipeline_version: Mapped[str] = mapped_column(String(50), default="summary-v2", nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_summary: Mapped[str | None] = mapped_column(String(255), nullable=True)
    retryable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    origin_auth_valid: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    hitl_status: Mapped[str] = mapped_column(
        String(30), default=HitlStatus.NOT_APPLICABLE.value, nullable=False
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True, nullable=False)


class PatientSummary(Base):
    __tablename__ = "patient_summaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    summary_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    patient_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("patients.id"), index=True, nullable=False
    )
    schema_version: Mapped[str] = mapped_column(String(16), default="2.0", nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default=SummaryStatus.DRAFT.value, nullable=False
    )
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    ai_job_id: Mapped[int | None] = mapped_column(ForeignKey("ai_jobs.id"), nullable=True)
    generated_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    confirmed_by_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(nullable=True)


# ---- Append-only triggers for audit_log (PostgreSQL + SQLite) ----
_pg_audit_log_readonly = DDL(
    """
    CREATE OR REPLACE FUNCTION audit_log_readonly() RETURNS trigger AS $$
    BEGIN RAISE EXCEPTION 'audit_log is append-only'; END;
    $$ LANGUAGE plpgsql;
    DROP TRIGGER IF EXISTS audit_log_no_change ON audit_log;
    CREATE TRIGGER audit_log_no_change BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_readonly();
    """
)
_sqlite_audit_log_no_update = DDL(
    """
    CREATE TRIGGER IF NOT EXISTS audit_log_no_update
    BEFORE UPDATE ON audit_log
    BEGIN
        SELECT RAISE(ABORT, 'audit_log is append-only');
    END;
    """
)
_sqlite_audit_log_no_delete = DDL(
    """
    CREATE TRIGGER IF NOT EXISTS audit_log_no_delete
    BEFORE DELETE ON audit_log
    BEGIN
        SELECT RAISE(ABORT, 'audit_log is append-only');
    END;
    """
)

event.listen(
    AuditLog.__table__,
    "after_create",
    _pg_audit_log_readonly.execute_if(dialect="postgresql"),
)
event.listen(
    AuditLog.__table__,
    "after_create",
    _sqlite_audit_log_no_update.execute_if(dialect="sqlite"),
)
event.listen(
    AuditLog.__table__,
    "after_create",
    _sqlite_audit_log_no_delete.execute_if(dialect="sqlite"),
)

"""ORM models for EHR ingest runs, patients, append-only FHIR resources, and documents."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    DDL,
    JSON,
    Boolean,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    event,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.db import Base, utcnow


class IngestStatus(StrEnum):
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    SKIPPED = "SKIPPED"


class IngestRun(Base):
    __tablename__ = "ehr_ingest_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    source_file: Mapped[str] = mapped_column(String(255), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    patient_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    resource_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    new_versions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    errors: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), default=list, nullable=False
    )


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    full_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    gender: Mapped[str | None] = mapped_column(String(20), nullable=True)
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_ingest_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("ehr_ingest_runs.id"), nullable=True
    )


class FhirResource(Base):
    __tablename__ = "fhir_resources"
    __table_args__ = (
        Index("ix_fhir_patient_type", "patient_id", "resource_type"),
        Index("ix_fhir_patient_effective", "patient_id", "effective_at"),
        Index("ix_fhir_patient_encounter", "patient_id", "encounter_id"),
    )

    patient_id: Mapped[str] = mapped_column(
        ForeignKey("patients.id"), primary_key=True, nullable=False
    )
    resource_type: Mapped[str] = mapped_column(String(50), primary_key=True, nullable=False)
    resource_id: Mapped[str] = mapped_column(String(100), primary_key=True, nullable=False)
    version_id: Mapped[int] = mapped_column(Integer, primary_key=True, nullable=False)

    encounter_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    effective_at: Mapped[datetime | None] = mapped_column(nullable=True)
    status: Mapped[str | None] = mapped_column(String(50), nullable=True)
    code_system: Mapped[str | None] = mapped_column(String(255), nullable=True)
    code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    code_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_updated: Mapped[datetime | None] = mapped_column(nullable=True)
    full_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    subject_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    subject_mismatch: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    raw: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False
    )
    ingest_run_id: Mapped[int] = mapped_column(ForeignKey("ehr_ingest_runs.id"), nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True, nullable=False)
    form_key: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    effective_at: Mapped[datetime | None] = mapped_column(nullable=True)
    object_key: Mapped[str] = mapped_column(String(500), unique=True, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class DocumentSource(Base):
    __tablename__ = "document_sources"
    __table_args__ = (Index("ix_docsrc_resource", "resource_type", "resource_id"),)

    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True, nullable=False
    )
    resource_type: Mapped[str] = mapped_column(String(50), primary_key=True, nullable=False)
    resource_id: Mapped[str] = mapped_column(String(100), primary_key=True, nullable=False)
    version_id: Mapped[int] = mapped_column(Integer, nullable=False)


# ---- Append-only triggers for fhir_resources (PostgreSQL + SQLite) ----
_pg_fhir_readonly = DDL(
    """
    CREATE OR REPLACE FUNCTION fhir_resources_readonly() RETURNS trigger AS $$
    BEGIN RAISE EXCEPTION 'fhir_resources is append-only'; END;
    $$ LANGUAGE plpgsql;
    DROP TRIGGER IF EXISTS fhir_resources_no_change ON fhir_resources;
    CREATE TRIGGER fhir_resources_no_change BEFORE UPDATE OR DELETE ON fhir_resources
    FOR EACH ROW EXECUTE FUNCTION fhir_resources_readonly();
    """
)
_sqlite_fhir_no_update = DDL(
    """
    CREATE TRIGGER IF NOT EXISTS fhir_resources_no_update
    BEFORE UPDATE ON fhir_resources
    BEGIN
        SELECT RAISE(ABORT, 'fhir_resources is append-only');
    END;
    """
)
_sqlite_fhir_no_delete = DDL(
    """
    CREATE TRIGGER IF NOT EXISTS fhir_resources_no_delete
    BEFORE DELETE ON fhir_resources
    BEGIN
        SELECT RAISE(ABORT, 'fhir_resources is append-only');
    END;
    """
)

event.listen(
    FhirResource.__table__,
    "after_create",
    _pg_fhir_readonly.execute_if(dialect="postgresql"),
)
event.listen(
    FhirResource.__table__,
    "after_create",
    _sqlite_fhir_no_update.execute_if(dialect="sqlite"),
)
event.listen(
    FhirResource.__table__,
    "after_create",
    _sqlite_fhir_no_delete.execute_if(dialect="sqlite"),
)

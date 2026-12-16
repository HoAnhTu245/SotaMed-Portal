"""Pydantic schemas for EHR clinical read endpoints and ingest metadata."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class PatientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    full_name: str | None = None
    gender: str | None = None
    birth_date: date | None = None


class PatientListItem(PatientOut):
    summary_status: Literal["none", "unseen", "confirmed"] = "none"
    can_approve: bool = False
    expires_at: datetime | None = None
    access_source: Literal["assignment", "break_glass"] = "assignment"
    break_glass_active: bool = False


class EncounterOut(BaseModel):
    id: str
    status: str | None = None
    effective_at: datetime | None = None
    code_text: str | None = None


class PatientDetail(PatientListItem):
    resource_counts: dict[str, int]
    encounters: list[EncounterOut]


class ResourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    patient_id: str
    resource_type: str
    resource_id: str
    version_id: int
    encounter_id: str | None = None
    effective_at: datetime | None = None
    status: str | None = None
    code_system: str | None = None
    code: str | None = None
    code_text: str | None = None
    last_updated: datetime | None = None
    subject_mismatch: bool = False


class ResourceDetail(ResourceOut):
    available_versions: list[int]
    content_text: str | None = None
    raw: dict[str, Any]


class DocumentLink(BaseModel):
    id: int
    title: str
    form_key: str
    effective_at: datetime | None = None
    stale: bool = False
    size_bytes: int


class PatientSummaryOut(BaseModel):
    id: int
    summary_code: str
    patient_id: str
    schema_version: str
    status: str
    payload: dict[str, Any]
    ai_job_id: int | None = None
    generated_by: int
    generated_at: datetime
    confirmed_by: int | None = None
    confirmed_by_name: str | None = None
    confirmed_at: datetime | None = None


class IngestRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    started_at: datetime
    source_file: str
    sha256: str
    patient_id: str | None = None
    status: str
    resource_count: int
    new_versions: int
    errors: list[str]

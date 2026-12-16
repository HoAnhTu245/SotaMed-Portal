"""Pydantic schemas for authentication, users, assignments, PHI break-glass, and audit."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.auth.security import validate_password_bytes

ALLOWED_PHI_RESOURCES: frozenset[str] = frozenset(
    {
        "Patient",
        "Condition",
        "Observation",
        "MedicationRequest",
        "MedicationStatement",
        "Encounter",
        "DiagnosticReport",
        "DocumentReference",
        "AllergyIntolerance",
        "Procedure",
        "Immunization",
        "CarePlan",
    }
)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    full_name: str
    role: str
    practitioner_id: str | None = None
    is_active: bool


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=100)
    role: Literal["DOCTOR", "ADMIN"]
    practitioner_id: str | None = Field(default=None, max_length=50)

    @field_validator("username")
    @classmethod
    def _clean_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("username must not be blank")
        return cleaned

    @field_validator("password")
    @classmethod
    def _check_bcrypt_length(cls, value: str) -> str:
        validate_password_bytes(value)
        return value


class UserStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool | None = None
    role: Literal["DOCTOR", "ADMIN"] | None = None

    @model_validator(mode="after")
    def _require_any_field(self) -> UserStatusUpdate:
        if self.is_active is None and self.role is None:
            raise ValueError("At least one of is_active or role must be provided")
        return self


class AssignmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doctor_id: int = Field(ge=1)
    patient_id: str = Field(min_length=1, max_length=50)
    can_approve: bool = False
    reason: str = Field(min_length=1, max_length=255)
    expires_at: datetime | None = None


class AdminAssignmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    can_approve: bool | None = None
    reason: str | None = Field(default=None, min_length=1, max_length=255)
    expires_at: datetime | None = None
    clear_expires_at: bool = False


class AssignmentOut(BaseModel):
    id: int
    doctor_id: int
    doctor_username: str | None = None
    doctor_full_name: str | None = None
    patient_id: str
    can_approve: bool
    reason: str
    granted_by: int | None = None
    granted_at: datetime
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    is_active: bool


class AdminPatientDoctorOption(BaseModel):
    doctor_id: int
    username: str
    full_name: str
    can_approve: bool
    expires_at: datetime | None = None


class AdminPatientOptionOut(BaseModel):
    patient_id: str
    active_doctors: list[AdminPatientDoctorOption]


class PhiRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    patient_id: str = Field(min_length=1, max_length=50)
    incident_code: str | None = Field(default=None, min_length=1, max_length=50)
    reason: str = Field(min_length=1, max_length=500)
    resources: list[str] = Field(min_length=1)
    duration_minutes: int = Field(default=60, ge=15, le=480)

    @field_validator("resources")
    @classmethod
    def _validate_resources(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in values:
            res = item.strip()
            if res not in ALLOWED_PHI_RESOURCES:
                raise ValueError(f"Unsupported PHI resource type: {res}")
            if res not in seen:
                seen.add(res)
                cleaned.append(res)
        return cleaned


class PhiDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve: bool
    note: str | None = Field(default=None, max_length=255)
    duration_minutes: int | None = Field(default=None, ge=15, le=480)


class PhiApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=255)
    duration_minutes: int | None = Field(default=None, ge=15, le=480)


class PhiRevokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=255)


class PhiRequestOut(BaseModel):
    id: int
    incident_code: str
    patient_id: str
    requester_id: int
    requester_username: str | None = None
    requester_role: str | None = None
    reason: str
    resources: list[str]
    duration_minutes: int
    status: str
    decided_by: int | None = None
    decision_note: str | None = None
    decided_at: datetime | None = None
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime


class PhiScopeResourceOut(BaseModel):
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


class PhiScopeOut(BaseModel):
    request_id: int
    patient_id: str
    status: str
    expires_at: datetime | None = None
    resources: list[PhiScopeResourceOut]


class AuditLogOut(BaseModel):
    id: int
    ts: datetime
    user_id: int | None = None
    username: str | None = None
    action: str
    result: str
    patient_id: str | None = None
    resource: str | None = None
    detail: str | None = None
    anomaly_burst: bool = False
    duration_ms: int | None = None
    metadata: dict[str, Any] | None = None

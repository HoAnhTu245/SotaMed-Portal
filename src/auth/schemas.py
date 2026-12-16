"""Pydantic schemas for authentication, users, assignments, and PHI scope."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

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

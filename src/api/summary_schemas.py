"""Pydantic schemas for summary responses and section views."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class SummaryView(BaseModel):
    id: int
    summary_code: str
    patient_id: str
    schema_version: str
    status: str
    payload: dict[str, Any]
    cache_hit: bool = False
    ai_job_id: int | None = None
    generated_by: int
    generated_at: datetime
    confirmed_by: int | None = None
    confirmed_by_name: str | None = None
    confirmed_at: datetime | None = None


class SummarySectionOut(BaseModel):
    patient_id: str
    section: str
    data: Any

"""Summary LLM cache ORM model and deterministic SHA-256 cache-key helpers."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Integer, String, UniqueConstraint, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from src.db import Base, utcnow
from src.ehr.models import FhirResource

SUMMARY_CODE_VERSION = "summary-v2.0"


class SummaryLlmCache(Base):
    __tablename__ = "summary_llm_cache"
    __table_args__ = (
        UniqueConstraint("section", "patient_id", "input_hash", name="uq_summary_llm_cache_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    section: Mapped[str] = mapped_column(String(30), nullable=False)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True, nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    output: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


def compute_summary_input_hash(
    *,
    section: str,
    patient_id: str,
    resources: list[FhirResource],
    model: str,
) -> str:
    """Compute SHA-256 cache key from code version, model, and sorted FHIR resource versions."""
    resource_tokens = sorted(
        f"{row.resource_type}/{row.resource_id}@{row.version_id}" for row in resources
    )
    raw = "|".join([SUMMARY_CODE_VERSION, section, patient_id, model, *resource_tokens])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get_cached_section(
    db: Session,
    *,
    section: str,
    patient_id: str,
    input_hash: str,
) -> SummaryLlmCache | None:
    """Fetch cached LLM section output matching (section, patient_id, input_hash)."""
    return db.scalar(
        select(SummaryLlmCache).where(
            SummaryLlmCache.section == section,
            SummaryLlmCache.patient_id == patient_id,
            SummaryLlmCache.input_hash == input_hash,
        )
    )


def put_cached_section(
    db: Session,
    *,
    section: str,
    patient_id: str,
    input_hash: str,
    model: str,
    output: dict[str, Any],
) -> SummaryLlmCache:
    """Persist or update a cached LLM section output."""
    existing = get_cached_section(db, section=section, patient_id=patient_id, input_hash=input_hash)
    if existing is not None:
        existing.model = model
        existing.output = output
        existing.created_at = utcnow()
        db.flush()
        return existing

    row = SummaryLlmCache(
        section=section,
        patient_id=patient_id,
        input_hash=input_hash,
        model=model,
        output=output,
        created_at=utcnow(),
    )
    db.add(row)
    db.flush()
    return row

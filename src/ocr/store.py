"""External prescription OCR scan and saved prescription ORM models."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import Boolean, Date, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.db import Base, utcnow


class RxScanStatus(StrEnum):
    PENDING = "PENDING"
    OK = "OK"
    HANDWRITTEN = "HANDWRITTEN"
    EMPTY = "EMPTY"
    FAIL = "FAIL"


class RxScan(Base):
    __tablename__ = "external_rx_scans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    patient_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("patients.id"), index=True, nullable=False
    )
    doctor_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default=RxScanStatus.PENDING.value, nullable=False
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lines: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    patient_check: Mapped[str] = mapped_column(String(10), default="missing", nullable=False)


class ExternalRx(Base):
    __tablename__ = "external_rx"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    patient_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("patients.id"), index=True, nullable=False
    )
    doctor_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    scan_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    rx_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    facility: Mapped[str | None] = mapped_column(String(200), nullable=True)
    prescription_code: Mapped[str | None] = mapped_column(String(100), index=True, nullable=True)
    patient_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    lines_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(nullable=True)

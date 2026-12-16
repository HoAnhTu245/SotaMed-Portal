"""Assistant conversation exchange ORM model."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.db import Base, utcnow


class AssistantExchange(Base):
    __tablename__ = "assistant_exchanges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    patient_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("patients.id"), index=True, nullable=False
    )
    doctor_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    reply_json: Mapped[str] = mapped_column(Text, nullable=False)
    steps_json: Mapped[str] = mapped_column(Text, nullable=False)
    seconds: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True, nullable=False)

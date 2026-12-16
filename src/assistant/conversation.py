"""Assistant conversation exchange ORM model and 24-hour TTL purge."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import Float, ForeignKey, Integer, String, Text, delete, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from src.config import get_settings
from src.db import Base, as_utc, utcnow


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


def purge_expired_exchanges(db: Session, *, ttl_hours: int | None = None) -> int:
    """Delete AssistantExchange rows older than ASSISTANT_HISTORY_TTL_HOURS."""
    hours = ttl_hours if ttl_hours is not None else get_settings().ASSISTANT_HISTORY_TTL_HOURS
    cutoff = utcnow() - timedelta(hours=hours)
    rows = db.scalars(select(AssistantExchange)).all()
    expired_ids = [
        row.id for row in rows if (ts := as_utc(row.created_at)) is not None and ts < cutoff
    ]
    if not expired_ids:
        return 0
    db.execute(delete(AssistantExchange).where(AssistantExchange.id.in_(expired_ids)))
    db.commit()
    return len(expired_ids)

"""Assistant custom block ORM model and HMAC-SHA256 signing/verification."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from src.config import get_settings
from src.db import Base, utcnow


class AssistantBlock(Base):
    __tablename__ = "assistant_blocks"
    __table_args__ = (UniqueConstraint("patient_id", "doctor_id", name="uq_assistant_block_owner"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    patient_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("patients.id"), index=True, nullable=False
    )
    doctor_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


def _canonical_block_json(block: dict[str, Any]) -> str:
    return json.dumps(block, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sign_custom_block(*, patient_id: str, user_id: int, block: dict[str, Any]) -> str:
    """Compute HMAC-SHA256 signature for an Assistant CustomBlock preview."""
    secret = get_settings().JWT_SECRET.encode("utf-8")
    msg = f"{patient_id}:{user_id}:{_canonical_block_json(block)}".encode()
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def verify_custom_block(
    *, patient_id: str, user_id: int, block: dict[str, Any], token: str
) -> bool:
    """Constant-time verification of a CustomBlock HMAC signature."""
    expected = sign_custom_block(patient_id=patient_id, user_id=user_id, block=block)
    return hmac.compare_digest(expected, token.strip())


def get_doctor_block(db: Session, *, patient_id: str, doctor_id: int) -> AssistantBlock | None:
    """Fetch the single persisted AssistantBlock for (patient_id, doctor_id)."""
    return db.scalar(
        select(AssistantBlock).where(
            AssistantBlock.patient_id == patient_id,
            AssistantBlock.doctor_id == doctor_id,
        )
    )

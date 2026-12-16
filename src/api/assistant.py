"""Doctor Portal Clinical Assistant Q&A, history, and CustomBlock endpoints."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from src.assistant import service
from src.assistant.blocks import (
    AssistantBlock,
    get_doctor_block,
    sign_custom_block,
    verify_custom_block,
)
from src.auth.deps import audit, require_patient_access
from src.auth.models import AuditResult, User
from src.db import as_utc, get_db, utcnow
from src.services.llm import LlmServiceError

router = APIRouter(prefix="/api/v1", tags=["assistant"])


class AssistantHistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class AssistantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2000)
    history: list[AssistantHistoryMessage] = Field(default_factory=list, max_length=20)


class AssistantReply(BaseModel):
    answer: str
    citations: list[dict[str, Any]] = Field(default_factory=list)
    steps: list[dict[str, Any]] = Field(default_factory=list)
    blocked: bool = False
    reason: str | None = None
    seconds: float = 0.0


class ExchangeView(BaseModel):
    id: int
    patient_id: str
    question: str
    reply: dict[str, Any]
    steps: list[dict[str, Any]]
    seconds: float
    created_at: datetime


class CustomBlockPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: Literal["chart", "table"]
    title: str = Field(min_length=1, max_length=160)
    data: Any = None


class BlockPutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block: CustomBlockPayload
    token: str = Field(min_length=1, max_length=256)
    replace: bool = False


class BlockView(BaseModel):
    block: dict[str, Any] | None = None
    created_at: datetime | None = None


class BlockSignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block: CustomBlockPayload


@router.post("/patients/{patient_id}/assistant", response_model=AssistantReply)
def ask_assistant(
    patient_id: str,
    payload: AssistantRequest,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
    response: Response,
) -> AssistantReply:
    """Answer a doctor's clinical question grounded in patient_id FHIR records."""
    response.headers["Cache-Control"] = "no-store"
    try:
        result = service.ask_clinical_assistant(
            db,
            doctor=doctor,
            patient_id=patient_id,
            question=payload.question,
            history=[item.model_dump() for item in payload.history],
        )
    except LlmServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error_code": exc.error_code, "message": exc.error_summary},
        ) from exc
    return AssistantReply(**result)


@router.get("/patients/{patient_id}/assistant/history", response_model=list[ExchangeView])
def get_assistant_history(
    patient_id: str,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ExchangeView]:
    """List up to 50 recent non-expired assistant exchanges for (patient_id, doctor)."""
    rows = service.list_assistant_history(db, doctor_id=doctor.id, patient_id=patient_id, limit=50)
    return [ExchangeView(**row) for row in rows]


@router.delete("/patients/{patient_id}/assistant/history", status_code=status.HTTP_204_NO_CONTENT)
def delete_assistant_history(
    patient_id: str,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Clear persisted assistant conversation history for (patient_id, doctor)."""
    service.clear_assistant_history(db, doctor_id=doctor.id, patient_id=patient_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/patients/{patient_id}/assistant/block", response_model=BlockView)
def get_assistant_block(
    patient_id: str,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
) -> BlockView:
    """Fetch the doctor's persisted CustomBlock for this patient (or null)."""
    existing = get_doctor_block(db, patient_id=patient_id, doctor_id=doctor.id)
    if existing is None:
        return BlockView(block=None, created_at=None)
    return BlockView(
        block=json.loads(existing.payload_json),
        created_at=as_utc(existing.created_at),
    )


@router.post("/patients/{patient_id}/assistant/block/sign")
def sign_assistant_block_preview(
    patient_id: str,
    payload: BlockSignRequest,
    doctor: Annotated[User, Depends(require_patient_access)],
) -> dict[str, str]:
    """Generate HMAC-SHA256 verification token for a CustomBlock preview."""
    block_dict = payload.block.model_dump()
    token = sign_custom_block(patient_id=patient_id, user_id=doctor.id, block=block_dict)
    return {"token": token}


@router.put("/patients/{patient_id}/assistant/block", response_model=BlockView)
def put_assistant_block(
    patient_id: str,
    payload: BlockPutRequest,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
) -> BlockView:
    """Verify HMAC token and persist at most 1 CustomBlock per (patient_id, doctor_id)."""
    block_dict = payload.block.model_dump()
    if not verify_custom_block(
        patient_id=patient_id,
        user_id=doctor.id,
        block=block_dict,
        token=payload.token,
    ):
        audit(
            db,
            user_id=doctor.id,
            action="ACCESS_DENIED",
            result=AuditResult.DENIED.value,
            patient_id=patient_id,
            resource="assistant_block",
            detail="reason=invalid_hmac_token",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid custom block HMAC token",
        )

    existing = get_doctor_block(db, patient_id=patient_id, doctor_id=doctor.id)
    if existing is not None and not payload.replace:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Custom block already exists; pass replace=true to overwrite",
        )

    serialized = json.dumps(block_dict, ensure_ascii=False)
    if existing is not None:
        existing.payload_json = serialized
        existing.created_at = utcnow()
        row = existing
    else:
        row = AssistantBlock(
            patient_id=patient_id,
            doctor_id=doctor.id,
            payload_json=serialized,
            created_at=utcnow(),
        )
        db.add(row)

    db.commit()
    db.refresh(row)

    audit(
        db,
        user_id=doctor.id,
        action="SAVE_ASSISTANT_BLOCK",
        result=AuditResult.SUCCESS.value,
        patient_id=patient_id,
        resource=f"assistant_block/{row.id}",
        detail=f"mode={payload.block.type}",
    )
    return BlockView(block=block_dict, created_at=as_utc(row.created_at))


@router.delete("/patients/{patient_id}/assistant/block", status_code=status.HTTP_204_NO_CONTENT)
def delete_assistant_block(
    patient_id: str,
    doctor: Annotated[User, Depends(require_patient_access)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Delete the doctor's persisted CustomBlock for this patient."""
    existing = get_doctor_block(db, patient_id=patient_id, doctor_id=doctor.id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Custom block not found")
    db.delete(existing)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

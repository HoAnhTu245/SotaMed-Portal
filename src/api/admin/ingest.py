"""Admin Zero-PHI EHR ingest run inspection endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth.deps import require_admin
from src.auth.models import User
from src.db import get_db
from src.ehr.models import IngestRun
from src.ehr.schemas import IngestRunOut

router = APIRouter(tags=["admin-ingest"])


@router.get("/ehr/ingest-runs", response_model=list[IngestRunOut])
def list_ingest_runs(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[IngestRunOut]:
    """List EHR ingest runs (Zero-PHI metadata and error positions only)."""
    rows = db.scalars(select(IngestRun).order_by(IngestRun.id.desc()).limit(limit)).all()
    return [IngestRunOut.model_validate(row) for row in rows]

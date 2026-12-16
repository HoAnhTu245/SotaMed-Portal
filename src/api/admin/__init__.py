"""Admin Portal router aggregating governance, PHI, audit, and ingest endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from src.api.admin.audit import router as audit_router
from src.api.admin.ingest import router as ingest_router
from src.api.admin.phi import router as phi_router
from src.api.admin.users import router as users_router
from src.auth.deps import require_admin

router = APIRouter(
    prefix="/api/v1/admin",
    dependencies=[Depends(require_admin)],
)

router.include_router(users_router)
router.include_router(phi_router)
router.include_router(audit_router)
router.include_router(ingest_router)

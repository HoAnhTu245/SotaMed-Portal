"""Admin Zero-PHI audit log query, whitelist detail sanitization, and duration correlation."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from src.auth.deps import require_admin
from src.auth.models import AiJob, AuditLog, UsageTelemetry, User
from src.auth.schemas import AuditLogOut
from src.db import as_utc, get_db

router = APIRouter(tags=["admin-audit"])

_NUMERIC_OR_ID_KEYS: frozenset[str] = frozenset(
    {
        "new_job",
        "dur_ms",
        "ttc_ms",
        "steps",
        "tools",
        "warnings",
        "lines",
        "uncertain",
        "count",
        "job",
        "tokens",
        "target",
        "patients",
        "accesses",
        "request_id",
        "read_key",
        "doc_id",
        "version",
    }
)
_ENUM_KEYS: frozenset[str] = frozenset(
    {
        "flag",
        "polished",
        "patient",
        "mask",
        "leak",
        "status",
        "source",
        "mode",
        "role",
        "reason",
        "doc_type",
        "types",
    }
)
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.,:-]+$")
_SAFE_INT_RE = re.compile(r"^[0-9]+$")


def sanitize_audit_detail(detail: str | None) -> tuple[str | None, bool, dict[str, Any] | None]:
    """Whitelist-sanitize semicolon-delimited audit detail key=value pairs (Zero-PHI)."""
    if not detail:
        return None, False, None

    kept_tokens: list[str] = []
    meta: dict[str, Any] = {}
    anomaly_burst = False

    for raw_part in detail.split(";"):
        part = raw_part.strip()
        if "=" not in part:
            # Drop free text without key=value structure
            continue
        key, val = part.split("=", 1)
        key = key.strip()
        val = val.strip()
        if not val or not _SAFE_TOKEN_RE.match(val):
            continue

        if key in _NUMERIC_OR_ID_KEYS:
            if key == "read_key" or _SAFE_INT_RE.match(val):
                kept_tokens.append(f"{key}={val}")
                meta[key] = int(val) if _SAFE_INT_RE.match(val) else val
        elif key in _ENUM_KEYS:
            kept_tokens.append(f"{key}={val}")
            meta[key] = val
            if key == "flag" and val == "ANOMALY_BURST":
                anomaly_burst = True

    if not kept_tokens:
        return None, False, None
    return ";".join(kept_tokens), anomaly_burst, meta


def _correlate_duration_ms(db: Session, row: AuditLog, meta: dict[str, Any] | None) -> int | None:
    if meta:
        if isinstance(meta.get("dur_ms"), int):
            return int(meta["dur_ms"])
        if isinstance(meta.get("ttc_ms"), int):
            return int(meta["ttc_ms"])
        if row.action == "GENERATE_SUMMARY" and isinstance(meta.get("job"), int):
            job = db.get(AiJob, int(meta["job"]))
            if job is not None:
                return job.duration_ms

    if row.user_id is None:
        return None

    row_ts = as_utc(row.ts)
    if row_ts is None:
        return None

    window_start = row_ts - timedelta(seconds=5)
    window_end = row_ts + timedelta(seconds=900)
    telemetry_rows = db.scalars(
        select(UsageTelemetry).where(
            UsageTelemetry.user_id == row.user_id,
            UsageTelemetry.event_name == row.action,
            UsageTelemetry.ts >= window_start,
            UsageTelemetry.ts <= window_end,
        )
    ).all()
    if not telemetry_rows:
        return None

    best_match: UsageTelemetry | None = None
    best_delta: float | None = None
    for item in telemetry_rows:
        if row.patient_id and item.patient_id and item.patient_id != row.patient_id:
            continue
        item_ts = as_utc(item.ts)
        if item_ts is None:
            continue
        delta = abs((item_ts - row_ts).total_seconds())
        if best_delta is None or delta < best_delta:
            best_delta = delta
            best_match = item

    return best_match.duration_ms if best_match is not None else None


def _to_audit_log_out(
    db: Session, row: AuditLog, usernames_by_id: dict[int, str]
) -> AuditLogOut:
    sanitized_detail, anomaly_burst, meta = sanitize_audit_detail(row.detail)
    duration_ms = _correlate_duration_ms(db, row, meta)
    ts = as_utc(row.ts)
    assert ts is not None
    return AuditLogOut(
        id=row.id,
        ts=ts,
        user_id=row.user_id,
        username=usernames_by_id.get(row.user_id) if row.user_id is not None else None,
        action=row.action,
        result=row.result,
        patient_id=row.patient_id,
        resource=row.resource,
        detail=sanitized_detail,
        anomaly_burst=anomaly_burst,
        duration_ms=duration_ms,
        metadata=meta,
    )


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    q: str | None = None,
    user_id: int | None = None,
    action: str | None = None,
    result: str | None = None,
    resource: str | None = None,
    anomaly_only: bool = False,
    from_ts: datetime | None = None,
    to_ts: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AuditLogOut]:
    """Query Zero-PHI audit logs with filters, detail sanitization, and burst flags."""
    norm_from = as_utc(from_ts)
    norm_to = as_utc(to_ts)
    if norm_from is not None and norm_to is not None and norm_from > norm_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="from_ts must be <= to_ts",
        )

    stmt = select(AuditLog)
    if user_id is not None:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if action:
        stmt = stmt.where(AuditLog.action == action.strip())
    if result:
        stmt = stmt.where(AuditLog.result == result.strip().upper())
    if resource:
        stmt = stmt.where(AuditLog.resource.ilike(f"%{resource.strip()}%"))
    if anomaly_only:
        stmt = stmt.where(AuditLog.detail.ilike("%flag=ANOMALY_BURST%"))
    if norm_from is not None:
        stmt = stmt.where(AuditLog.ts >= norm_from)
    if norm_to is not None:
        stmt = stmt.where(AuditLog.ts <= norm_to)

    if q and q.strip():
        raw_q = q.strip()
        pattern = f"%{raw_q}%"
        matched_user_ids = list(
            db.scalars(select(User.id).where(User.username.ilike(pattern))).all()
        )
        conditions = [
            AuditLog.action.ilike(pattern),
            AuditLog.patient_id.ilike(pattern),
            AuditLog.resource.ilike(pattern),
        ]
        if matched_user_ids:
            conditions.append(AuditLog.user_id.in_(matched_user_ids))
        upper_q = raw_q.upper()
        if upper_q.startswith("USR-") and upper_q[4:].isdigit():
            conditions.append(AuditLog.user_id == int(upper_q[4:]))
        stmt = stmt.where(or_(*conditions))

    rows = db.scalars(
        stmt.order_by(AuditLog.ts.desc(), AuditLog.id.desc()).offset(offset).limit(limit)
    ).all()

    uid_set = {row.user_id for row in rows if row.user_id is not None}
    usernames_by_id: dict[int, str] = {}
    if uid_set:
        for uid, uname in db.execute(
            select(User.id, User.username).where(User.id.in_(uid_set))
        ).all():
            usernames_by_id[uid] = uname

    return [_to_audit_log_out(db, row, usernames_by_id) for row in rows]


@router.get("/audit-logs/{log_id}", response_model=AuditLogOut)
def get_audit_log(
    log_id: int,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AuditLogOut:
    """Get a single Zero-PHI audit log record by ID."""
    row = db.get(AuditLog, log_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Audit log entry not found"
        )
    usernames_by_id: dict[int, str] = {}
    if row.user_id is not None:
        user = db.get(User, row.user_id)
        if user is not None:
            usernames_by_id[user.id] = user.username
    return _to_audit_log_out(db, row, usernames_by_id)

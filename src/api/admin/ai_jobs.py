"""Admin AI Jobs monitoring, stale timeout reconciliation, and synchronous retry endpoints."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from src.auth.deps import audit, get_active_assignment, require_admin
from src.auth.models import (
    AiJob,
    AiJobStatus,
    AiJobType,
    AuditResult,
    User,
)
from src.db import as_utc, get_db, utcnow
from src.services.llm import LlmServiceError
from src.summary.pipeline import execute_summary_job

router = APIRouter(tags=["admin-ai-jobs"])

STALE_JOB_MINUTES = 10
_VN_TZ = timezone(timedelta(hours=7))


class AiJobOut(BaseModel):
    id: int
    job_code: str
    job_type: str
    patient_id: str | None = None
    requested_by: int | None = None
    requester_username: str | None = None
    parent_job_id: int | None = None
    status: str
    pipeline_version: str
    error_code: str | None = None
    error_summary: str | None = None
    retryable: bool
    origin_auth_valid: bool
    hitl_status: str
    duration_ms: int | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


class RetryEligibility(BaseModel):
    eligible: bool
    http_status: int | None = None
    reason: str | None = None


class AiJobDetailOut(AiJobOut):
    retry_eligibility: RetryEligibility
    child_job_ids: list[int]


class AiJobStatsOut(BaseModel):
    total: int
    pending: int
    running: int
    completed: int
    failed: int
    today_total: int
    today_failed: int
    reconciled_stale: int


def reconcile_stale_ai_jobs(db: Session) -> int:
    """Transition PENDING/RUNNING jobs older than 10 minutes to FAILED/AI_JOB_TIMEOUT."""
    now = utcnow()
    cutoff = now - timedelta(minutes=STALE_JOB_MINUTES)
    active_jobs = db.scalars(
        select(AiJob).where(
            AiJob.status.in_([AiJobStatus.PENDING.value, AiJobStatus.RUNNING.value])
        )
    ).all()
    count = 0
    for job in active_jobs:
        ref_time = as_utc(job.started_at) or as_utc(job.created_at)
        if ref_time is not None and ref_time < cutoff:
            job.status = AiJobStatus.FAILED.value
            job.error_code = "AI_JOB_TIMEOUT"
            job.error_summary = "Tác vụ bị gián đoạn hoặc quá thời gian chờ xử lý."
            job.finished_at = now
            job.retryable = job.job_type == AiJobType.SUMMARY_GENERATION.value
            count += 1
    if count > 0:
        db.commit()
    return count


def evaluate_retry(db: Session, job: AiJob) -> tuple[bool, int, str]:
    """Evaluate all 6 synchronous retry guards per docs/ARCHITECTURE.md."""
    if job.job_type != AiJobType.SUMMARY_GENERATION.value:
        return False, status.HTTP_400_BAD_REQUEST, "Only SUMMARY_GENERATION jobs are retryable"

    if job.status != AiJobStatus.FAILED.value:
        return False, status.HTTP_409_CONFLICT, f"Job status is {job.status}, expected FAILED"

    if job.patient_id:
        newer_active = db.scalar(
            select(AiJob.id)
            .where(
                AiJob.patient_id == job.patient_id,
                AiJob.job_type == AiJobType.SUMMARY_GENERATION.value,
                AiJob.id > job.id,
                AiJob.status.in_([AiJobStatus.RUNNING.value, AiJobStatus.COMPLETED.value]),
            )
            .limit(1)
        )
        if newer_active is not None:
            return (
                False,
                status.HTTP_409_CONFLICT,
                "A newer RUNNING or COMPLETED summary job exists for this patient",
            )

    existing_child = db.scalar(select(AiJob.id).where(AiJob.parent_job_id == job.id).limit(1))
    if existing_child is not None:
        return False, status.HTTP_409_CONFLICT, "A retry child job already exists"

    if not job.retryable:
        return False, status.HTTP_400_BAD_REQUEST, "Job is marked non-retryable"

    if not job.origin_auth_valid or job.requested_by is None or not job.patient_id:
        return False, status.HTTP_403_FORBIDDEN, "Origin authorization context is invalid"

    requester = db.get(User, job.requested_by)
    if requester is None or not requester.is_active:
        return False, status.HTTP_403_FORBIDDEN, "Origin requesting user is inactive"

    if get_active_assignment(db, doctor_id=requester.id, patient_id=job.patient_id) is None:
        return (
            False,
            status.HTTP_403_FORBIDDEN,
            "Origin doctor no longer has an active assignment for this patient",
        )

    return True, status.HTTP_200_OK, "Eligible"


def _lock_ai_job_row(db: Session, job_id: int) -> AiJob | None:
    bind = db.get_bind()
    dialect_name = bind.dialect.name if bind is not None else ""
    if dialect_name == "postgresql":
        return db.scalar(select(AiJob).where(AiJob.id == job_id).with_for_update())
    if dialect_name == "sqlite":
        db.execute(text("UPDATE ai_jobs SET status = status WHERE id = :jid"), {"jid": job_id})
    return db.get(AiJob, job_id)


def _to_ai_job_out(job: AiJob, usernames_by_id: dict[int, str]) -> AiJobOut:
    return AiJobOut(
        id=job.id,
        job_code=f"JOB-{job.id:04d}",
        job_type=job.job_type,
        patient_id=job.patient_id,
        requested_by=job.requested_by,
        requester_username=(
            usernames_by_id.get(job.requested_by) if job.requested_by is not None else None
        ),
        parent_job_id=job.parent_job_id,
        status=job.status,
        pipeline_version=job.pipeline_version,
        error_code=job.error_code,
        error_summary=job.error_summary,
        retryable=job.retryable,
        origin_auth_valid=job.origin_auth_valid,
        hitl_status=job.hitl_status,
        duration_ms=job.duration_ms,
        started_at=as_utc(job.started_at),
        finished_at=as_utc(job.finished_at),
        created_at=as_utc(job.created_at) or utcnow(),
    )


def _window_cutoff_utc(window: str) -> datetime | None:
    now = utcnow()
    if window == "24h":
        return now - timedelta(hours=24)
    if window == "7d":
        return now - timedelta(days=7)
    if window == "today":
        vn_now = now.astimezone(_VN_TZ)
        vn_midnight = vn_now.replace(hour=0, minute=0, second=0, microsecond=0)
        return vn_midnight.astimezone(UTC)
    return None


@router.get("/ai-jobs/stats", response_model=AiJobStatsOut)
def get_ai_job_stats(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AiJobStatsOut:
    """Reconcile stale jobs (>10m) and return Zero-PHI aggregate AI job stats."""
    reconciled = reconcile_stale_ai_jobs(db)
    jobs = db.scalars(select(AiJob)).all()
    today_cutoff = _window_cutoff_utc("today")
    assert today_cutoff is not None

    pending = sum(1 for j in jobs if j.status == AiJobStatus.PENDING.value)
    running = sum(1 for j in jobs if j.status == AiJobStatus.RUNNING.value)
    completed = sum(1 for j in jobs if j.status == AiJobStatus.COMPLETED.value)
    failed = sum(1 for j in jobs if j.status == AiJobStatus.FAILED.value)

    today_jobs = [
        j for j in jobs if (cts := as_utc(j.created_at)) is not None and cts >= today_cutoff
    ]
    today_failed = sum(1 for j in today_jobs if j.status == AiJobStatus.FAILED.value)

    return AiJobStatsOut(
        total=len(jobs),
        pending=pending,
        running=running,
        completed=completed,
        failed=failed,
        today_total=len(today_jobs),
        today_failed=today_failed,
        reconciled_stale=reconciled,
    )


@router.get("/ai-jobs", response_model=list[AiJobOut])
def list_ai_jobs(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    q: str | None = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    job_type: str | None = None,
    window: Literal["all", "today", "24h", "7d"] = "all",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AiJobOut]:
    """Reconcile stale jobs and list Zero-PHI AI job records."""
    reconcile_stale_ai_jobs(db)

    stmt = select(AiJob)
    if status_filter:
        stmt = stmt.where(AiJob.status == status_filter.strip().upper())
    if job_type:
        stmt = stmt.where(AiJob.job_type == job_type.strip().upper())
    cutoff = _window_cutoff_utc(window)
    if cutoff is not None:
        stmt = stmt.where(AiJob.created_at >= cutoff)

    if q and q.strip():
        raw_q = q.strip()
        pattern = f"%{raw_q}%"
        matched_uids = list(db.scalars(select(User.id).where(User.username.ilike(pattern))).all())
        conditions = [
            AiJob.patient_id.ilike(pattern),
            AiJob.error_code.ilike(pattern),
        ]
        if matched_uids:
            conditions.append(AiJob.requested_by.in_(matched_uids))
        upper_q = raw_q.upper()
        if upper_q.startswith("JOB-") and upper_q[4:].isdigit():
            conditions.append(AiJob.id == int(upper_q[4:]))
        stmt = stmt.where(or_(*conditions))

    rows = db.scalars(stmt.order_by(AiJob.id.desc()).offset(offset).limit(limit)).all()
    uid_set = {r.requested_by for r in rows if r.requested_by is not None}
    usernames: dict[int, str] = {}
    if uid_set:
        for uid, uname in db.execute(
            select(User.id, User.username).where(User.id.in_(uid_set))
        ).all():
            usernames[uid] = uname

    return [_to_ai_job_out(r, usernames) for r in rows]


@router.get("/ai-jobs/{job_id}", response_model=AiJobDetailOut)
def get_ai_job_detail(
    job_id: int,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AiJobDetailOut:
    """Reconcile stale jobs and return Zero-PHI AI job detail with retry eligibility."""
    reconcile_stale_ai_jobs(db)
    job = db.get(AiJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI job not found")

    eligible, http_code, reason = evaluate_retry(db, job)
    child_ids = list(
        db.scalars(
            select(AiJob.id).where(AiJob.parent_job_id == job.id).order_by(AiJob.id.asc())
        ).all()
    )
    usernames: dict[int, str] = {}
    if job.requested_by is not None:
        user = db.get(User, job.requested_by)
        if user is not None:
            usernames[user.id] = user.username

    base = _to_ai_job_out(job, usernames)
    return AiJobDetailOut(
        **base.model_dump(),
        retry_eligibility=RetryEligibility(
            eligible=eligible,
            http_status=None if eligible else http_code,
            reason=None if eligible else reason,
        ),
        child_job_ids=child_ids,
    )


@router.post(
    "/ai-jobs/{job_id}/retry", response_model=AiJobOut, status_code=status.HTTP_201_CREATED
)
def retry_ai_job(
    job_id: int,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AiJobOut:
    """Lock parent job, verify retry guards, spawn child RUNNING job, and run synchronously."""
    reconcile_stale_ai_jobs(db)
    job = _lock_ai_job_row(db, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI job not found")

    eligible, http_code, reason = evaluate_retry(db, job)
    if not eligible:
        raise HTTPException(status_code=http_code, detail=reason)

    now = utcnow()
    child = AiJob(
        job_type=AiJobType.SUMMARY_GENERATION.value,
        patient_id=job.patient_id,
        requested_by=job.requested_by,
        parent_job_id=job.id,
        status=AiJobStatus.RUNNING.value,
        pipeline_version=job.pipeline_version,
        origin_auth_valid=True,
        hitl_status=job.hitl_status,
        started_at=now,
        created_at=now,
    )
    db.add(child)
    db.commit()
    db.refresh(child)

    assert job.requested_by is not None
    with contextlib.suppress(LlmServiceError):
        execute_summary_job(db, job=child, actor_id=job.requested_by)

    db.refresh(child)
    audit(
        db,
        user_id=admin.id,
        action="RETRY_AI_JOB",
        result=(
            AuditResult.SUCCESS.value
            if child.status == AiJobStatus.COMPLETED.value
            else AuditResult.FAIL.value
        ),
        patient_id=child.patient_id,
        resource=f"ai_job/{job.id}",
        detail=f"new_job={child.id};status={child.status}",
    )

    usernames: dict[int, str] = {}
    if child.requested_by is not None:
        user = db.get(User, child.requested_by)
        if user is not None:
            usernames[user.id] = user.username
    return _to_ai_job_out(child, usernames)

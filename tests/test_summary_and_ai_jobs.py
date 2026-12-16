"""Tests for AI clinical summarization, cache hits, failure classification, and Admin AI jobs."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth.models import (
    AiJob,
    AiJobStatus,
    AiJobType,
    AuditLog,
    HitlStatus,
    PatientSummary,
    SummaryStatus,
    User,
)
from src.db import utcnow
from src.summary.cache import SummaryLlmCache


def _login(client: TestClient, username: str, password: str = "Demo@123") -> str:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_summary_generation_cache_hit_and_hitl_workflow(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin_tok = _login(client, "admin")
    hang_tok = _login(client, "bs.hang")
    duc_tok = _login(client, "bs.duc")

    # Access enforcement: admin -> 403, unassigned/expired bs.duc -> 404
    assert (
        client.post("/api/v1/patients/SYN-001/summary", headers=_auth(admin_tok)).status_code == 403
    )
    assert (
        client.post("/api/v1/patients/SYN-001/summary", headers=_auth(duc_tok)).status_code == 404
    )

    # First generation -> miss, creates AiJob + PatientSummary(DRAFT) + cache rows
    gen1 = client.post("/api/v1/patients/SYN-001/summary", headers=_auth(hang_tok))
    assert gen1.status_code == 201, gen1.text
    assert gen1.headers["cache-control"] == "no-store"
    body1 = gen1.json()
    assert body1["status"] == SummaryStatus.DRAFT.value
    assert body1["cache_hit"] is False
    assert body1["ai_job_id"] is not None

    job1 = db_session.get(AiJob, body1["ai_job_id"])
    assert job1 is not None
    assert job1.status == AiJobStatus.COMPLETED.value
    assert job1.hitl_status == HitlStatus.PENDING_REVIEW.value

    cache_rows = db_session.scalars(
        select(SummaryLlmCache).where(SummaryLlmCache.patient_id == "SYN-001")
    ).all()
    assert len(cache_rows) == 2  # history + last_visit

    # Second generation must hit summary_llm_cache without invoking generate_text
    def _fail_if_called(**_kwargs):
        raise AssertionError("LLM should not be called on cache hit")

    monkeypatch.setattr("src.summary.pipeline.generate_text", _fail_if_called)
    gen2 = client.post("/api/v1/patients/SYN-001/summary", headers=_auth(hang_tok))
    assert gen2.status_code == 201
    body2 = gen2.json()
    assert body2["cache_hit"] is True

    # Section reads & invalid section 404
    sec_resp = client.get("/api/v1/patients/SYN-001/summary/overview", headers=_auth(hang_tok))
    assert sec_resp.status_code == 200
    assert sec_resp.json()["data"]["patient_id"] == "SYN-001"
    assert (
        client.get(
            "/api/v1/patients/SYN-001/summary/unknown_sec", headers=_auth(hang_tok)
        ).status_code
        == 404
    )

    # Stale summary edit -> 409; Locked Labs -> 422; Unknown SourceRef -> 422
    assert (
        client.patch(
            f"/api/v1/summaries/{body1['id']}",
            headers=_auth(hang_tok),
            json={"version": 1, "blocks": [{"title": "Bệnh nền", "entries": []}]},
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/api/v1/summaries/{body2['id']}",
            headers=_auth(hang_tok),
            json={"version": 1, "blocks": [{"title": "Chỉ số", "entries": []}]},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/summaries/{body2['id']}",
            headers=_auth(hang_tok),
            json={
                "version": 1,
                "blocks": [
                    {
                        "title": "Bệnh nền",
                        "entries": [
                            {
                                "text": "Edited",
                                "source": {
                                    "resource_type": "Condition",
                                    "resource_id": "forged-id",
                                    "version_id": 1,
                                },
                            }
                        ],
                    }
                ],
            },
        ).status_code
        == 422
    )

    # Valid edit creates a new DRAFT row preserving history, then confirm sets APPROVED
    valid_source = body2["payload"]["sources"][0]
    edit_resp = client.patch(
        f"/api/v1/summaries/{body2['id']}",
        headers=_auth(hang_tok),
        json={
            "version": 1,
            "blocks": [
                {
                    "title": "Bệnh nền",
                    "column": "right",
                    "entries": [{"text": "Đã rà soát", "source": valid_source}],
                }
            ],
        },
    )
    assert edit_resp.status_code == 200
    edited = edit_resp.json()
    assert edited["id"] > body2["id"]
    assert edited["status"] == SummaryStatus.DRAFT.value

    confirm_resp = client.post(f"/api/v1/summaries/{edited['id']}/confirm", headers=_auth(hang_tok))
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["status"] == SummaryStatus.CONFIRMED.value
    db_session.expire_all()
    updated_job = db_session.get(AiJob, edited["ai_job_id"])
    assert updated_job is not None
    assert updated_job.hitl_status == HitlStatus.APPROVED.value


def test_summary_failure_classification_zero_phi(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    hang_tok = _login(client, "bs.hang")

    def _boom_with_phi(**_kwargs):
        raise RuntimeError(
            "Traceback: Trần Văn Hùng DOB 1966-05-14 GD4360112300011 raw secret boom"
        )

    monkeypatch.setattr("src.summary.pipeline.generate_text", _boom_with_phi)
    fail_resp = client.post("/api/v1/patients/SYN-001/summary", headers=_auth(hang_tok))
    assert fail_resp.status_code == 500
    detail = fail_resp.json()["detail"]
    assert detail["error_code"] == "SUMMARY_PIPELINE_ERROR"
    assert "Trần Văn Hùng" not in str(detail)
    assert "Traceback" not in str(detail)

    failed_job = db_session.scalar(
        select(AiJob)
        .where(AiJob.patient_id == "SYN-001", AiJob.status == AiJobStatus.FAILED.value)
        .order_by(AiJob.id.desc())
    )
    assert failed_job is not None
    assert failed_job.error_code == "SUMMARY_PIPELINE_ERROR"
    assert "Trần Văn Hùng" not in (failed_job.error_summary or "")
    assert "Traceback" not in (failed_job.error_summary or "")

    # Timeout -> 503 AI_JOB_TIMEOUT
    def _timeout(**_kwargs):
        raise TimeoutError("upstream timeout with PHI Nguyễn Thị Thu Hương")

    monkeypatch.setattr("src.summary.pipeline.generate_text", _timeout)
    timeout_resp = client.post("/api/v1/patients/SYN-002/summary", headers=_auth(hang_tok))
    assert timeout_resp.status_code == 503
    assert timeout_resp.json()["detail"]["error_code"] == "AI_JOB_TIMEOUT"
    assert "Nguyễn Thị Thu Hương" not in str(timeout_resp.json())

    # Verify audit_log has zero PHI
    logs = db_session.scalars(select(AuditLog)).all()
    combined = " ".join(f"{r.action} {r.detail or ''} {r.resource or ''}" for r in logs)
    assert "Trần Văn Hùng" not in combined
    assert "Nguyễn Thị Thu Hương" not in combined


def test_admin_ai_jobs_reconciliation_and_retry(client: TestClient, db_session: Session) -> None:
    admin_tok = _login(client, "admin")
    hang_tok = _login(client, "bs.hang")

    # Non-admin denied
    assert client.get("/api/v1/admin/ai-jobs", headers=_auth(hang_tok)).status_code == 403

    # Create a stale RUNNING job (> 10 minutes old) for SYN-007
    bs_hang = db_session.scalar(select(User).where(User.username == "bs.hang"))
    assert bs_hang is not None
    stale_job = AiJob(
        job_type=AiJobType.SUMMARY_GENERATION.value,
        patient_id="SYN-007",
        requested_by=bs_hang.id,
        status=AiJobStatus.RUNNING.value,
        pipeline_version="summary-v2",
        origin_auth_valid=True,
        started_at=utcnow() - timedelta(minutes=15),
        created_at=utcnow() - timedelta(minutes=15),
    )
    db_session.add(stale_job)
    db_session.commit()
    db_session.refresh(stale_job)

    # Reading stats/jobs reconciles stale job -> FAILED / AI_JOB_TIMEOUT / retryable=True
    stats_resp = client.get("/api/v1/admin/ai-jobs/stats", headers=_auth(admin_tok))
    assert stats_resp.status_code == 200
    assert stats_resp.json()["reconciled_stale"] >= 1

    detail_resp = client.get(f"/api/v1/admin/ai-jobs/{stale_job.id}", headers=_auth(admin_tok))
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["status"] == AiJobStatus.FAILED.value
    assert detail["error_code"] == "AI_JOB_TIMEOUT"
    assert detail["retry_eligibility"]["eligible"] is True

    # Zero-PHI check on admin list
    jobs_list = client.get("/api/v1/admin/ai-jobs", headers=_auth(admin_tok)).json()
    assert "Hoàng Minh Quân" not in str(jobs_list)
    assert "Trần Văn Hùng" not in str(jobs_list)

    # Retry stale job -> creates child COMPLETED job & PatientSummary
    retry_resp = client.post(
        f"/api/v1/admin/ai-jobs/{stale_job.id}/retry", headers=_auth(admin_tok)
    )
    assert retry_resp.status_code == 201, retry_resp.text
    child = retry_resp.json()
    assert child["parent_job_id"] == stale_job.id
    assert child["status"] == AiJobStatus.COMPLETED.value

    created_summary = db_session.scalar(
        select(PatientSummary).where(PatientSummary.ai_job_id == child["id"])
    )
    assert created_summary is not None

    # Re-retrying same parent job -> 409
    assert (
        client.post(
            f"/api/v1/admin/ai-jobs/{stale_job.id}/retry", headers=_auth(admin_tok)
        ).status_code
        == 409
    )

    # Seeded VALIDATION_FAILED job (retryable=False) -> 400
    non_retryable = db_session.scalar(select(AiJob).where(AiJob.error_code == "VALIDATION_FAILED"))
    assert non_retryable is not None
    assert (
        client.post(
            f"/api/v1/admin/ai-jobs/{non_retryable.id}/retry", headers=_auth(admin_tok)
        ).status_code
        == 400
    )

    # Deactivated requester on seeded FHIR_FETCH job -> 403
    fhir_fail = db_session.scalar(select(AiJob).where(AiJob.error_code == "FHIR_FETCH"))
    assert fhir_fail is not None and fhir_fail.requested_by is not None
    req_user = db_session.get(User, fhir_fail.requested_by)
    assert req_user is not None
    req_user.is_active = False
    db_session.commit()
    assert (
        client.post(
            f"/api/v1/admin/ai-jobs/{fhir_fail.id}/retry", headers=_auth(admin_tok)
        ).status_code
        == 403
    )

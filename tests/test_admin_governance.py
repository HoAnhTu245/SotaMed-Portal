"""Tests for Admin governance APIs: users, assignments, four-eyes rule, and Zero-PHI audit."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth.deps import audit
from src.auth.models import AuditLog, AuditResult, DoctorPatient, User
from src.db import utcnow


def _login(client: TestClient, username: str, password: str = "Demo@123") -> str:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_admin_user_lifecycle_and_self_lock_guard(client: TestClient) -> None:
    admin_tok = _login(client, "admin")
    hang_tok = _login(client, "bs.hang")

    # Non-admin denied on all /admin/* routes
    assert client.get("/api/v1/admin/users", headers=_auth(hang_tok)).status_code == 403

    # Create doctor user
    create_resp = client.post(
        "/api/v1/admin/users",
        headers=_auth(admin_tok),
        json={
            "username": "bs.minh",
            "password": "StrongPassword@123",
            "full_name": "BS. Minh",
            "role": "DOCTOR",
            "practitioner_id": "pr-minh",
        },
    )
    assert create_resp.status_code == 201
    new_doc = create_resp.json()
    assert new_doc["username"] == "bs.minh"
    assert new_doc["role"] == "DOCTOR"

    # Duplicate username -> 409; >72-byte UTF-8 password -> 422
    assert (
        client.post(
            "/api/v1/admin/users",
            headers=_auth(admin_tok),
            json={
                "username": "bs.minh",
                "password": "StrongPassword@123",
                "full_name": "BS. Minh 2",
                "role": "DOCTOR",
            },
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/admin/users",
            headers=_auth(admin_tok),
            json={
                "username": "bs.longpw",
                "password": "a" * 73,
                "full_name": "BS. Long",
                "role": "DOCTOR",
            },
        ).status_code
        == 422
    )

    # Search by USR-{id}
    found = client.get(
        f"/api/v1/admin/users?q=USR-{new_doc['id']}", headers=_auth(admin_tok)
    ).json()
    assert len(found) == 1 and found[0]["id"] == new_doc["id"]

    # Self-lock protection for admin
    admin_me = client.get("/api/v1/me", headers=_auth(admin_tok)).json()
    assert (
        client.patch(
            f"/api/v1/admin/users/{admin_me['id']}",
            headers=_auth(admin_tok),
            json={"is_active": False},
        ).status_code
        == 400
    )

    # Login new doctor -> deactivate -> token_version incremented -> JWT invalidated (401)
    minh_tok = _login(client, "bs.minh", "StrongPassword@123")
    assert client.get("/api/v1/me", headers=_auth(minh_tok)).status_code == 200

    deact = client.patch(
        f"/api/v1/admin/users/{new_doc['id']}",
        headers=_auth(admin_tok),
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False
    assert client.get("/api/v1/me", headers=_auth(minh_tok)).status_code == 401

    # Reactivate, login again, then force revoke-sessions -> old token rejected
    client.patch(
        f"/api/v1/admin/users/{new_doc['id']}",
        headers=_auth(admin_tok),
        json={"is_active": True},
    )
    minh_tok2 = _login(client, "bs.minh", "StrongPassword@123")
    assert (
        client.post(
            f"/api/v1/admin/users/{new_doc['id']}/revoke-sessions",
            headers=_auth(admin_tok),
        ).status_code
        == 200
    )
    assert client.get("/api/v1/me", headers=_auth(minh_tok2)).status_code == 401


def test_admin_assignments_four_eyes_and_atomic_patch(
    client: TestClient, db_session: Session
) -> None:
    admin_tok = _login(client, "admin")

    # Create a new doctor as admin -> four-eyes rule blocks same admin setting can_approve=True
    created_doc = client.post(
        "/api/v1/admin/users",
        headers=_auth(admin_tok),
        json={
            "username": "bs.anh",
            "password": "StrongPassword@123",
            "full_name": "BS. Anh",
            "role": "DOCTOR",
        },
    ).json()

    four_eyes_resp = client.post(
        "/api/v1/admin/assignments",
        headers=_auth(admin_tok),
        json={
            "doctor_id": created_doc["id"],
            "patient_id": "SYN-003",
            "can_approve": True,
            "reason": "Thử nghiệm bốn mắt",
        },
    )
    assert four_eyes_resp.status_code == 403
    denied_log = db_session.scalar(
        select(AuditLog)
        .where(AuditLog.action == "ACCESS_DENIED", AuditLog.patient_id == "SYN-003")
        .order_by(AuditLog.id.desc())
    )
    assert denied_log is not None
    assert "self_created_can_approve" in (denied_log.detail or "")

    # Assigning with can_approve=False succeeds; duplicate active assignment -> 409
    ok_assign = client.post(
        "/api/v1/admin/assignments",
        headers=_auth(admin_tok),
        json={
            "doctor_id": created_doc["id"],
            "patient_id": "SYN-003",
            "can_approve": False,
            "reason": "Phân công điều trị",
            "expires_at": (utcnow() + timedelta(days=7)).isoformat(),
        },
    )
    assert ok_assign.status_code == 201
    assign_id = ok_assign.json()["id"]

    assert (
        client.post(
            "/api/v1/admin/assignments",
            headers=_auth(admin_tok),
            json={
                "doctor_id": created_doc["id"],
                "patient_id": "SYN-003",
                "can_approve": False,
                "reason": "Duplicate",
            },
        ).status_code
        == 409
    )

    # Atomic PATCH update succeeds while active, returns 403 on four-eyes, 409 after revoke
    assert (
        client.patch(
            f"/api/v1/admin/assignments/{assign_id}",
            headers=_auth(admin_tok),
            json={"can_approve": True},
        ).status_code
        == 403
    )
    patched = client.patch(
        f"/api/v1/admin/assignments/{assign_id}",
        headers=_auth(admin_tok),
        json={"reason": "Gia hạn theo dõi", "clear_expires_at": True},
    )
    assert patched.status_code == 200
    assert patched.json()["expires_at"] is None

    revoked = client.delete(
        f"/api/v1/admin/assignments/{assign_id}", headers=_auth(admin_tok)
    )
    assert revoked.status_code == 200
    assert revoked.json()["is_active"] is False

    assert (
        client.patch(
            f"/api/v1/admin/assignments/{assign_id}",
            headers=_auth(admin_tok),
            json={"reason": "Should fail after revoke"},
        ).status_code
        == 409
    )

    # Zero-PHI patient-options check
    opts = client.get("/api/v1/admin/patient-options", headers=_auth(admin_tok)).json()
    assert len(opts) == 10
    opts_text = str(opts)
    assert "Trần Văn Hùng" not in opts_text
    assert "1966-05-14" not in opts_text
    assert "0900 112 301" not in opts_text

    # Ensure bs.duc's seeded expired assignment cannot be patched (409)
    bs_duc = db_session.scalar(select(User).where(User.username == "bs.duc"))
    assert bs_duc is not None
    expired_row = db_session.scalar(
        select(DoctorPatient).where(
            DoctorPatient.doctor_id == bs_duc.id, DoctorPatient.patient_id == "SYN-001"
        )
    )
    assert expired_row is not None
    assert (
        client.patch(
            f"/api/v1/admin/assignments/{expired_row.id}",
            headers=_auth(admin_tok),
            json={"reason": "Should fail on expired"},
        ).status_code
        == 409
    )


def test_admin_audit_logs_filtering_and_zero_phi(
    client: TestClient, db_session: Session
) -> None:
    admin_tok = _login(client, "admin")
    bs_hang = db_session.scalar(select(User).where(User.username == "bs.hang"))
    assert bs_hang is not None

    # Insert an audit row with mixed free text + allowlisted tokens -> free text stripped on read
    db_session.add(
        AuditLog(
            user_id=bs_hang.id,
            action="VIEW_SUMMARY",
            result=AuditResult.SUCCESS.value,
            patient_id="SYN-001",
            resource="summary/SUM-0001",
            detail="Trần Văn Hùng free text;role=DOCTOR;dur_ms=42",
        )
    )
    db_session.commit()

    # Trigger ANOMALY_BURST (>10 distinct patients in 60s)
    for i in range(1, 12):
        audit(
            db_session,
            user_id=bs_hang.id,
            action="VIEW_PATIENT",
            result=AuditResult.SUCCESS.value,
            patient_id=f"SYN-{i:03d}",
            detail="source=list",
        )

    # Filter anomaly_only=true
    burst_logs = client.get(
        "/api/v1/admin/audit-logs?anomaly_only=true", headers=_auth(admin_tok)
    ).json()
    assert len(burst_logs) >= 1
    assert burst_logs[0]["anomaly_burst"] is True
    assert "flag=ANOMALY_BURST" in (burst_logs[0]["detail"] or "")

    # Verify whitelist sanitization dropped free text / PHI
    sum_logs = client.get(
        "/api/v1/admin/audit-logs?action=VIEW_SUMMARY&q=bs.hang", headers=_auth(admin_tok)
    ).json()
    assert len(sum_logs) >= 1
    assert sum_logs[0]["detail"] == "role=DOCTOR;dur_ms=42"
    assert sum_logs[0]["duration_ms"] == 42
    assert "Trần Văn Hùng" not in str(sum_logs)

    # Invalid time window -> 422
    assert (
        client.get(
            "/api/v1/admin/audit-logs?from_ts=2026-12-17T00:00:00Z&to_ts=2026-12-16T00:00:00Z",
            headers=_auth(admin_tok),
        ).status_code
        == 422
    )

    # Zero-PHI ingest runs
    ingest_runs = client.get(
        "/api/v1/admin/ehr/ingest-runs", headers=_auth(admin_tok)
    ).json()
    assert len(ingest_runs) == 10
    assert "Trần Văn Hùng" not in str(ingest_runs)

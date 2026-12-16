"""Tests for JWT authentication, token_version invalidation, RBAC, and break-glass access."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth.deps import require_admin, require_doctor, require_patient_access
from src.auth.models import PhiAccessRequest, PhiRequestStatus, User
from src.auth.security import create_access_token, hash_password, verify_password
from src.db import utcnow
from src.main import create_app


def _login(client: TestClient, username: str, password: str = "Demo@123") -> str:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["token_type"] == "bearer"
    return body["access_token"]


def test_password_72_byte_limit() -> None:
    long_pw = "a" * 73
    with pytest.raises(ValueError, match="72-byte"):
        hash_password(long_pw)
    assert verify_password(long_pw, hash_password("Demo@123")) is False


def test_login_me_and_logout_invalidation(client: TestClient) -> None:
    # Unauthenticated -> 401
    assert client.get("/api/v1/me").status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 401

    # Bad credentials -> 401
    bad_pw = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
    assert bad_pw.status_code == 401
    bad_user = client.post("/api/v1/auth/login", json={"username": "nobody", "password": "wrong"})
    assert bad_user.status_code == 401

    token = _login(client, "bs.hang")
    headers = {"Authorization": f"Bearer {token}"}

    me_resp = client.get("/api/v1/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["username"] == "bs.hang"
    assert me_resp.json()["role"] == "DOCTOR"

    auth_me_resp = client.get("/api/v1/auth/me", headers=headers)
    assert auth_me_resp.status_code == 200
    assert auth_me_resp.json()["practitioner_id"] == "pr-hang"

    # Logout increments token_version -> old JWT immediately rejected
    logout_resp = client.post("/api/v1/auth/logout", headers=headers)
    assert logout_resp.status_code == 204
    assert client.get("/api/v1/me", headers=headers).status_code == 401


def test_expired_jwt_and_deactivated_user_rejected(client: TestClient, db_session: Session) -> None:
    admin = db_session.scalar(select(User).where(User.username == "admin"))
    assert admin is not None

    expired_token = create_access_token(
        user_id=admin.id,
        username=admin.username,
        role="ADMIN",
        token_version=admin.token_version,
        expires_minutes=-5,
    )
    assert (
        client.get("/api/v1/me", headers={"Authorization": f"Bearer {expired_token}"}).status_code
        == 401
    )

    live_token = _login(client, "bs.duc")
    bs_duc = db_session.scalar(select(User).where(User.username == "bs.duc"))
    assert bs_duc is not None
    bs_duc.is_active = False
    db_session.commit()

    assert (
        client.get("/api/v1/me", headers={"Authorization": f"Bearer {live_token}"}).status_code
        == 401
    )


def test_rbac_guards_and_patient_access(isolated_db, db_session: Session) -> None:
    app = create_app()

    @app.get("/api/v1/_test/admin")
    def _admin_only(_user: Annotated[User, Depends(require_admin)]) -> dict[str, str]:
        return {"ok": "admin"}

    @app.get("/api/v1/_test/doctor")
    def _doctor_only(_user: Annotated[User, Depends(require_doctor)]) -> dict[str, str]:
        return {"ok": "doctor"}

    @app.get("/api/v1/_test/patients/{patient_id}")
    def _patient_guard(
        patient_id: str,
        _user: Annotated[User, Depends(require_patient_access)],
    ) -> dict[str, str]:
        return {"patient_id": patient_id}

    with TestClient(app) as tc:
        admin_tok = _login(tc, "admin")
        hang_tok = _login(tc, "bs.hang")
        trang_tok = _login(tc, "bs.trang")
        duc_tok = _login(tc, "bs.duc")

        # Role enforcement (403 on wrong role)
        assert (
            tc.get(
                "/api/v1/_test/admin", headers={"Authorization": f"Bearer {admin_tok}"}
            ).status_code
            == 200
        )
        assert (
            tc.get(
                "/api/v1/_test/admin", headers={"Authorization": f"Bearer {hang_tok}"}
            ).status_code
            == 403
        )
        assert (
            tc.get(
                "/api/v1/_test/doctor", headers={"Authorization": f"Bearer {admin_tok}"}
            ).status_code
            == 403
        )
        assert (
            tc.get(
                "/api/v1/_test/doctor", headers={"Authorization": f"Bearer {hang_tok}"}
            ).status_code
            == 200
        )
        assert (
            tc.get(
                "/api/v1/_test/patients/SYN-001", headers={"Authorization": f"Bearer {admin_tok}"}
            ).status_code
            == 403
        )

        # Assignment enforcement (active vs unassigned vs expired)
        assert (
            tc.get(
                "/api/v1/_test/patients/SYN-001", headers={"Authorization": f"Bearer {hang_tok}"}
            ).status_code
            == 200
        )
        assert (
            tc.get(
                "/api/v1/_test/patients/SYN-004", headers={"Authorization": f"Bearer {trang_tok}"}
            ).status_code
            == 200
        )
        assert (
            tc.get(
                "/api/v1/_test/patients/SYN-001", headers={"Authorization": f"Bearer {trang_tok}"}
            ).status_code
            == 404
        )
        assert (
            tc.get(
                "/api/v1/_test/patients/SYN-009", headers={"Authorization": f"Bearer {duc_tok}"}
            ).status_code
            == 200
        )
        # SYN-001 for bs.duc is expired -> rejected (404)
        assert (
            tc.get(
                "/api/v1/_test/patients/SYN-001", headers={"Authorization": f"Bearer {duc_tok}"}
            ).status_code
            == 404
        )

        # Approved active break-glass grants access; expired/revoked revokes it
        bs_duc = db_session.scalar(select(User).where(User.username == "bs.duc"))
        assert bs_duc is not None
        assert (
            tc.get(
                "/api/v1/_test/patients/SYN-002", headers={"Authorization": f"Bearer {duc_tok}"}
            ).status_code
            == 404
        )

        bg = PhiAccessRequest(
            incident_code="INC-2026-001",
            patient_id="SYN-002",
            requester_id=bs_duc.id,
            reason="Cấp cứu ngoài giờ",
            resources_csv="Patient,Condition",
            duration_minutes=60,
            status=PhiRequestStatus.ACTIVE.value,
            expires_at=utcnow() + timedelta(minutes=60),
        )
        db_session.add(bg)
        db_session.commit()

        assert (
            tc.get(
                "/api/v1/_test/patients/SYN-002", headers={"Authorization": f"Bearer {duc_tok}"}
            ).status_code
            == 200
        )

        bg.expires_at = utcnow() - timedelta(minutes=1)
        db_session.commit()
        assert (
            tc.get(
                "/api/v1/_test/patients/SYN-002", headers={"Authorization": f"Bearer {duc_tok}"}
            ).status_code
            == 404
        )

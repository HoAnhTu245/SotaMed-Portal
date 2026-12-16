"""Tests for EHR clinical read endpoints and break-glass PHI access workflow."""

from __future__ import annotations

import base64
import json
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth.models import PatientSummary, PhiAccessRequest, SummaryStatus, User
from src.db import utcnow
from src.ehr.models import Document, DocumentSource, FhirResource, IngestRun


def _login(client: TestClient, username: str, password: str = "Demo@123") -> str:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_doctor_patient_list_scoping_and_can_approve(client: TestClient) -> None:
    admin_tok = _login(client, "admin")
    hang_tok = _login(client, "bs.hang")
    trang_tok = _login(client, "bs.trang")
    duc_tok = _login(client, "bs.duc")

    assert client.get("/api/v1/patients", headers=_auth(admin_tok)).status_code == 403

    hang_patients = client.get("/api/v1/patients", headers=_auth(hang_tok)).json()
    assert [p["id"] for p in hang_patients] == [f"SYN-{i:03d}" for i in range(1, 11)]
    assert all(p["can_approve"] is True for p in hang_patients)
    assert all(p["access_source"] == "assignment" for p in hang_patients)

    trang_patients = client.get("/api/v1/patients", headers=_auth(trang_tok)).json()
    assert [p["id"] for p in trang_patients] == [f"SYN-{i:03d}" for i in range(4, 9)]
    assert all(p["can_approve"] is True for p in trang_patients)

    duc_patients = client.get("/api/v1/patients", headers=_auth(duc_tok)).json()
    assert [p["id"] for p in duc_patients] == ["SYN-009", "SYN-010"]
    assert all(p["can_approve"] is False for p in duc_patients)


def test_doctor_ehr_detail_resources_documents_and_summaries(
    client: TestClient, db_session: Session
) -> None:
    hang_tok = _login(client, "bs.hang")
    bs_hang = db_session.scalar(select(User).where(User.username == "bs.hang"))
    assert bs_hang is not None

    detail_resp = client.get("/api/v1/patients/SYN-001", headers=_auth(hang_tok))
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["id"] == "SYN-001"
    assert detail["full_name"] == "Trần Văn Hùng"
    assert detail["can_approve"] is True
    assert detail["resource_counts"]["Condition"] >= 1
    assert len(detail["encounters"]) >= 1

    # Filter resources & invalid type -> 422
    res_list = client.get(
        "/api/v1/patients/SYN-001/resources?type=Condition", headers=_auth(hang_tok)
    )
    assert res_list.status_code == 200
    assert len(res_list.json()) == 1
    assert (
        client.get(
            "/api/v1/patients/SYN-001/resources?type=InvalidType", headers=_auth(hang_tok)
        ).status_code
        == 422
    )

    # Add DocumentReference + Document + newer version to verify decode & stale flag
    ingest = db_session.scalar(select(IngestRun).where(IngestRun.patient_id == "SYN-001"))
    assert ingest is not None
    encoded_note = base64.b64encode("<p>Đường huyết ổn định</p>".encode()).decode("ascii")
    doc_ref_v1 = FhirResource(
        patient_id="SYN-001",
        resource_type="DocumentReference",
        resource_id="docref-1",
        version_id=1,
        raw={
            "resourceType": "DocumentReference",
            "id": "docref-1",
            "content": [{"attachment": {"contentType": "text/html", "data": encoded_note}}],
        },
        ingest_run_id=ingest.id,
    )
    doc_ref_v2 = FhirResource(
        patient_id="SYN-001",
        resource_type="DocumentReference",
        resource_id="docref-1",
        version_id=2,
        raw={
            "resourceType": "DocumentReference",
            "id": "docref-1",
            "content": [{"attachment": {"contentType": "text/html", "data": encoded_note}}],
        },
        ingest_run_id=ingest.id,
    )
    doc = Document(
        patient_id="SYN-001",
        form_key="tom_tat",
        title="Phiếu khám ngoại trú",
        effective_at=utcnow(),
        object_key="patients/SYN-001/doc-1.pdf",
        sha256="a" * 64,
        size_bytes=1024,
    )
    db_session.add_all([doc_ref_v1, doc_ref_v2, doc])
    db_session.flush()
    db_session.add(
        DocumentSource(
            document_id=doc.id,
            resource_type="DocumentReference",
            resource_id="docref-1",
            version_id=1,
        )
    )
    db_session.commit()

    res_detail = client.get(
        "/api/v1/patients/SYN-001/resources/DocumentReference/docref-1?version=1",
        headers=_auth(hang_tok),
    )
    assert res_detail.status_code == 200
    body = res_detail.json()
    assert body["available_versions"] == [2, 1]
    assert body["content_text"] == "Đường huyết ổn định"

    docs_resp = client.get("/api/v1/patients/SYN-001/documents", headers=_auth(hang_tok))
    assert docs_resp.status_code == 200
    assert docs_resp.json()[0]["stale"] is True

    # Summaries: 404 before any summary exists, 200 once saved
    assert (
        client.get("/api/v1/patients/SYN-001/summary/latest", headers=_auth(hang_tok)).status_code
        == 404
    )
    db_session.add(
        PatientSummary(
            summary_code="SUM-0001",
            patient_id="SYN-001",
            status=SummaryStatus.CONFIRMED.value,
            payload_json=json.dumps({"overview": {"note": "Ổn định"}}),
            generated_by=bs_hang.id,
            confirmed_by=bs_hang.id,
            confirmed_by_name=bs_hang.full_name,
            confirmed_at=utcnow(),
        )
    )
    db_session.commit()

    latest_sum = client.get("/api/v1/patients/SYN-001/summary/latest", headers=_auth(hang_tok))
    assert latest_sum.status_code == 200
    assert latest_sum.headers["cache-control"] == "no-store"
    assert latest_sum.json()["summary_code"] == "SUM-0001"
    summaries_resp = client.get(
        "/api/v1/patients/SYN-001/summaries", headers=_auth(hang_tok)
    )
    assert len(summaries_resp.json()) == 1


def test_break_glass_doctor_request_admin_approve_expire_and_revoke(
    client: TestClient, db_session: Session
) -> None:
    admin_tok = _login(client, "admin")
    duc_tok = _login(client, "bs.duc")

    # bs.duc has an expired assignment on SYN-001 -> denied (404)
    assert client.get("/api/v1/patients/SYN-001", headers=_auth(duc_tok)).status_code == 404

    # Doctor cannot request break-glass on an already-assigned patient (SYN-009 -> 409)
    dup_resp = client.post(
        "/api/v1/phi-requests",
        headers=_auth(duc_tok),
        json={
            "patient_id": "SYN-009",
            "reason": "Already assigned",
            "resources": ["Patient"],
            "duration_minutes": 30,
        },
    )
    assert dup_resp.status_code == 409

    # bs.duc requests break-glass for SYN-001
    req_resp = client.post(
        "/api/v1/phi-requests",
        headers=_auth(duc_tok),
        json={
            "patient_id": "SYN-001",
            "reason": "Cấp cứu tụt đường huyết ngoài giờ trực",
            "resources": ["Patient", "Condition"],
            "duration_minutes": 30,
        },
    )
    assert req_resp.status_code == 201
    req_id = req_resp.json()["id"]
    assert req_resp.json()["status"] == "PENDING_APPROVAL"

    # Doctor lists own requests; still denied SYN-001 before approval
    my_reqs = client.get("/api/v1/phi-requests", headers=_auth(duc_tok)).json()
    assert any(r["id"] == req_id for r in my_reqs)
    assert client.get("/api/v1/patients/SYN-001", headers=_auth(duc_tok)).status_code == 404

    # Admin lists pending and approves with 45-minute window
    pending = client.get(
        "/api/v1/admin/phi-requests?status=PENDING_APPROVAL", headers=_auth(admin_tok)
    ).json()
    assert any(r["id"] == req_id for r in pending)

    approve_resp = client.post(
        f"/api/v1/admin/phi-requests/{req_id}/approve",
        headers=_auth(admin_tok),
        json={"duration_minutes": 45, "note": "Xác nhận trực cấp cứu"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "ACTIVE"
    assert approve_resp.json()["expires_at"] is not None

    # bs.duc now sees SYN-001 via break-glass and can read clinical detail
    duc_list = client.get("/api/v1/patients", headers=_auth(duc_tok)).json()
    syn1_item = next(p for p in duc_list if p["id"] == "SYN-001")
    assert syn1_item["access_source"] == "break_glass"
    assert syn1_item["break_glass_active"] is True
    assert syn1_item["can_approve"] is False
    assert client.get("/api/v1/patients/SYN-001", headers=_auth(duc_tok)).status_code == 200

    # Simulate expiration in DB -> lazy EXPIRED transition and immediate denial
    bg_row = db_session.get(PhiAccessRequest, req_id)
    assert bg_row is not None
    bg_row.expires_at = utcnow() - timedelta(seconds=10)
    db_session.commit()

    assert client.get("/api/v1/patients/SYN-001", headers=_auth(duc_tok)).status_code == 404
    after_exp = client.get(
        f"/api/v1/admin/phi-requests/{req_id}", headers=_auth(admin_tok)
    ).json()
    assert after_exp["status"] == "EXPIRED"

    # Admin revoke workflow on SYN-002
    req2 = client.post(
        "/api/v1/phi-requests",
        headers=_auth(duc_tok),
        json={
            "patient_id": "SYN-002",
            "reason": "Hội chẩn khẩn",
            "resources": ["Patient"],
            "duration_minutes": 60,
        },
    ).json()
    client.post(
        f"/api/v1/admin/phi-requests/{req2['id']}/approve",
        headers=_auth(admin_tok),
        json={},
    )
    assert client.get("/api/v1/patients/SYN-002", headers=_auth(duc_tok)).status_code == 200

    revoke_resp = client.post(
        f"/api/v1/admin/phi-requests/{req2['id']}/revoke",
        headers=_auth(admin_tok),
        json={"note": "Kết thúc hội chẩn"},
    )
    assert revoke_resp.status_code == 200
    assert revoke_resp.json()["status"] == "REVOKED"
    assert client.get("/api/v1/patients/SYN-002", headers=_auth(duc_tok)).status_code == 404
    assert (
        client.post(
            f"/api/v1/admin/phi-requests/{req2['id']}/revoke",
            headers=_auth(admin_tok),
            json={},
        ).status_code
        == 409
    )


def test_admin_phi_request_doctor_approval_and_zero_phi_scope(
    client: TestClient, db_session: Session
) -> None:
    admin_tok = _login(client, "admin")
    trang_tok = _login(client, "bs.trang")
    duc_tok = _login(client, "bs.duc")

    # Admin requests PHI scope on SYN-004 (bs.trang has can_approve=True on SYN-004)
    create_resp = client.post(
        "/api/v1/admin/phi-requests",
        headers=_auth(admin_tok),
        json={
            "patient_id": "SYN-004",
            "incident_code": "INC-SEC-01",
            "reason": "Kiểm tra sai lệch mã ICD",
            "resources": ["Condition"],
            "duration_minutes": 30,
        },
    )
    assert create_resp.status_code == 201
    req_id = create_resp.json()["id"]

    # Admin cannot self-approve own request (403)
    assert (
        client.post(
            f"/api/v1/admin/phi-requests/{req_id}/approve",
            headers=_auth(admin_tok),
            json={},
        ).status_code
        == 403
    )

    # bs.duc lacks can_approve on SYN-004 -> 403
    assert (
        client.post(
            f"/api/v1/phi-requests/{req_id}/decision",
            headers=_auth(duc_tok),
            json={"approve": True},
        ).status_code
        == 403
    )

    # bs.trang sees it in pending queue and approves
    pending = client.get("/api/v1/phi-requests/pending", headers=_auth(trang_tok)).json()
    assert any(r["id"] == req_id for r in pending)

    decision = client.post(
        f"/api/v1/phi-requests/{req_id}/decision",
        headers=_auth(trang_tok),
        json={"approve": True, "note": "Đồng ý kiểm tra"},
    )
    assert decision.status_code == 200
    assert decision.json()["status"] == "ACTIVE"

    # Mark a mismatched resource to ensure scope excludes subject_mismatch=True
    ingest = db_session.scalar(select(IngestRun).where(IngestRun.patient_id == "SYN-004"))
    assert ingest is not None
    db_session.add(
        FhirResource(
            patient_id="SYN-004",
            resource_type="Condition",
            resource_id="cond-mismatch",
            version_id=1,
            subject_mismatch=True,
            raw={"resourceType": "Condition", "id": "cond-mismatch"},
            ingest_run_id=ingest.id,
        )
    )
    db_session.commit()

    # Admin inspects Zero-PHI scope: excludes raw & subject_mismatch
    scope_resp = client.get(
        f"/api/v1/admin/phi-requests/{req_id}/scope", headers=_auth(admin_tok)
    )
    assert scope_resp.status_code == 200
    scope = scope_resp.json()
    assert scope["patient_id"] == "SYN-004"
    assert len(scope["resources"]) == 1
    assert "raw" not in scope["resources"][0]
    assert scope["resources"][0]["resource_id"] != "cond-mismatch"

    # Resource outside approved types -> 403
    assert (
        client.get(
            f"/api/v1/admin/phi-requests/{req_id}/scope?resource_type=Observation",
            headers=_auth(admin_tok),
        ).status_code
        == 403
    )

"""Tests for configuration validation, UTC normalization, and health endpoints."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.auth.models import AuditLog, AuditResult
from src.config import DEFAULT_JWT_SECRET, Settings
from src.db import as_utc, utcnow


def test_production_rejects_default_or_short_jwt_secret() -> None:
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(APP_ENV="production", JWT_SECRET=DEFAULT_JWT_SECRET)

    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(APP_ENV="production", JWT_SECRET="too-short-secret")

    prod = Settings(
        APP_ENV="production",
        JWT_SECRET="prod-secret-key-with-more-than-32-characters!",
        DEMO_MODE=True,
    )
    assert prod.DEMO_MODE is False


def test_utc_helpers_and_sqlite_roundtrip(db_session: Session) -> None:
    naive = datetime(2026, 12, 16, 8, 0, 0)
    normalized = as_utc(naive)
    assert normalized is not None
    assert normalized.tzinfo == UTC

    bangkok_tz = timezone(timedelta(hours=7))
    aware_vn = datetime(2026, 12, 16, 15, 0, 0, tzinfo=bangkok_tz)
    assert as_utc(aware_vn) == datetime(2026, 12, 16, 8, 0, 0, tzinfo=UTC)

    entry = AuditLog(
        ts=naive,
        user_id=None,
        action="TEST_UTC",
        result=AuditResult.SUCCESS.value,
        detail="mode=unit",
    )
    db_session.add(entry)
    db_session.commit()
    db_session.refresh(entry)

    assert entry.ts.tzinfo == UTC
    assert entry.ts < utcnow() + timedelta(days=3650)


def test_health_endpoints(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    for path in ("/health", "/api/v1/health"):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["db"] == "ok"

    monkeypatch.setattr("src.main.check_db", lambda: False)
    resp_down = client.get("/api/v1/health")
    assert resp_down.status_code == 503
    assert resp_down.json()["status"] == "error"
    assert resp_down.json()["db"] == "down"

"""Shared pytest fixtures for SotaMed Portal Milestone 1 tests."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.config import reset_settings_cache
from src.db import get_session_factory, reset_engine
from src.main import create_app
from src.seed import seed_all


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Path, None, None]:
    """Configure an isolated SQLite database for each test and seed it."""
    db_file = tmp_path / "test_sotamed.db"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("JWT_SECRET", "test-only-jwt-secret-key-at-least-32-bytes")
    monkeypatch.setenv("SEED_PASSWORD", "Demo@123")

    reset_settings_cache()
    reset_engine()
    seed_all()
    try:
        yield db_file
    finally:
        reset_engine()
        reset_settings_cache()


@pytest.fixture()
def db_session(isolated_db: Path) -> Generator[Session, None, None]:
    """Yield a SQLAlchemy Session bound to the isolated seeded database."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(isolated_db: Path) -> Generator[TestClient, None, None]:
    """Yield a FastAPI TestClient wired to the isolated seeded database."""
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client

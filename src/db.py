"""Database engine, session management, and UTC datetime normalization."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, Engine, create_engine, event, text
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool
from sqlalchemy.types import TypeDecorator

from src.config import get_settings


def utcnow() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(UTC)


def as_utc(dt: datetime | None) -> datetime | None:
    """Normalize a datetime to timezone-aware UTC.

    Naive datetimes (such as those returned by SQLite) are assumed to be UTC.
    """
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """SQLAlchemy DateTime(timezone=True) that always binds and returns UTC-aware datetimes."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return as_utc(value)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return as_utc(value)


class Base(DeclarativeBase):
    """Declarative base for all SotaMed Portal ORM models."""

    type_annotation_map = {
        datetime: UTCDateTime(),
    }


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def is_postgres_url(url: str) -> bool:
    """Return True if DATABASE_URL targets PostgreSQL."""
    return url.startswith("postgresql")


def is_sqlite_url(url: str) -> bool:
    """Return True if DATABASE_URL targets SQLite."""
    return url.startswith("sqlite")


def _build_engine(database_url: str) -> Engine:
    """Create SQLAlchemy Engine configured for PostgreSQL or SQLite."""
    if is_postgres_url(database_url):
        return create_engine(
            database_url,
            poolclass=NullPool,
            connect_args={"connect_timeout": 3, "prepare_threshold": None},
            future=True,
        )

    if is_sqlite_url(database_url):
        connect_args: dict[str, Any] = {"check_same_thread": False}
        kwargs: dict[str, Any] = {
            "connect_args": connect_args,
            "future": True,
        }
        if database_url in ("sqlite://", "sqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool
        else:
            # Ensure parent directory exists for file-backed SQLite DBs
            raw_path = database_url.replace("sqlite:///", "", 1)
            if raw_path and raw_path != ":memory:":
                db_path = Path(raw_path)
                db_path.parent.mkdir(parents=True, exist_ok=True)

        engine = create_engine(database_url, **kwargs)

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    return create_engine(database_url, future=True)


def get_engine() -> Engine:
    """Lazily initialize and return the global SQLAlchemy Engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = _build_engine(settings.DATABASE_URL)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the global sessionmaker bound to the lazy Engine."""
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(
            bind=get_engine(),
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
    return _SessionLocal


def reset_engine() -> None:
    """Dispose and clear the cached Engine and SessionLocal (for tests)."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy Session."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def release_connection(session: Session) -> None:
    """Commit any active transaction before long-running network/LLM/OCR calls."""
    if session.in_transaction():
        session.commit()


def check_db() -> bool:
    """Return True if the database responds to SELECT 1, else False."""
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False

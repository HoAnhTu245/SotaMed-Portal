# SotaMed Portal

**SotaMed Portal** is a clean-room clinical summary and governance web application authored by `HoAnhTu245` (`hoanhtu30112005@gmail.com`).

For the full technical blueprint, database schema, API contracts, and AI/OCR pipeline specifications, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Milestone 1 Scope (Implemented)
- Repository hygiene and environment configuration (`.gitignore`, `.env.example`, `requirements.txt`, `pyproject.toml`).
- Configuration and UTC-safe SQLAlchemy 2.x database layer (`src/config.py`, `src/db.py`) supporting PostgreSQL 16 (`NullPool`) and SQLite.
- Complete ORM models and append-only database triggers (`src/auth/models.py`, `src/ehr/models.py`, `src/summary/cache.py`, `src/assistant/conversation.py`, `src/assistant/blocks.py`, `src/ocr/store.py`).
- Idempotent seed runner (`src/seed.py`, `src/auth/seed.py`) populating demo accounts (`admin`, `bs.hang`, `bs.trang`, `bs.duc`) and synthetic patients `SYN-001`..`SYN-010`.
- FastAPI application skeleton (`src/main.py`) with `/health`, `/api/v1/health`, JWT authentication (`/api/v1/auth/login`, `/api/v1/auth/logout`, `/api/v1/me`, `/api/v1/auth/me`), RBAC guards, break-glass checks, and Zero-PHI audit logging with `ANOMALY_BURST` detection.

## Windows Local Setup

1. **Copy environment template** (never commit `.env`):
   ```powershell
   Copy-Item .env.example .env
   ```
   For local SQLite development, set `DATABASE_URL=sqlite:///./data/app.db` in `.env`.

2. **Seed the database** (idempotent):
   ```powershell
   & "C:\Program Files\Python313\python.exe" -m src.seed
   ```

3. **Run the API server**:
   ```powershell
   & "C:\Program Files\Python313\python.exe" -m uvicorn src.main:app --reload --port 8000
   ```

## Demo Accounts (Development Seed)
Default password: `Demo@123` (configurable via `SEED_PASSWORD` in `.env`):

| Username | Full Name | Role | Assigned Patients | `can_approve` |
|---|---|---|---|---|
| `admin` | Quản trị viên | `ADMIN` | — | — |
| `bs.hang` | BS. Hằng | `DOCTOR` | `SYN-001`..`SYN-010` | `True` |
| `bs.trang` | BS. Trang | `DOCTOR` | `SYN-004`..`SYN-008` | `True` |
| `bs.duc` | BS. Đức | `DOCTOR` | `SYN-009`..`SYN-010` (`SYN-001` expired) | `False` |

## Verification Commands

Run unit and integration tests:
```powershell
& "C:\Program Files\Python313\python.exe" -m pytest tests/ --basetemp=.pytest_tmp
```

Run linter:
```powershell
& "C:\Program Files\Python313\python.exe" -m ruff check .
```

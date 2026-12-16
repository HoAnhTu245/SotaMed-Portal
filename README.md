# SotaMed Portal

**SotaMed Portal** is a clean-room clinical summary and governance web application authored by `HoAnhTu245` (`hoanhtu30112005@gmail.com`).

For the full technical blueprint, database schema, API contracts, and AI/OCR pipeline specifications, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Milestone 1 & 2 Scope (Implemented)

### Milestone 1 — Foundation, Models, Seed & Auth
- Repository hygiene and environment configuration (`.gitignore`, `.env.example`, `requirements.txt`, `pyproject.toml`).
- Configuration and UTC-safe SQLAlchemy 2.x database layer (`src/config.py`, `src/db.py`) supporting PostgreSQL 16 (`NullPool`) and SQLite.
- Complete ORM models and append-only database triggers (`src/auth/models.py`, `src/ehr/models.py`, `src/summary/cache.py`, `src/assistant/conversation.py`, `src/assistant/blocks.py`, `src/ocr/store.py`).
- Idempotent seed runner (`src/seed.py`, `src/auth/seed.py`) populating demo accounts (`admin`, `bs.hang`, `bs.trang`, `bs.duc`) and synthetic patients `SYN-001`..`SYN-010`.
- JWT authentication (`/api/v1/auth/login`, `/api/v1/auth/logout`, `/api/v1/me`, `/api/v1/auth/me`), RBAC guards, and Zero-PHI audit logging with `ANOMALY_BURST` detection.

### Milestone 2 — Clinical EHR Read APIs, Break-glass PHI Workflow & Admin Governance
- **Doctor EHR Read APIs** (`src/ehr/schemas.py`, `src/ehr/repository.py`, `src/ehr/documents.py`, `src/ehr/service.py`, `src/ehr/routes.py`):
  - `GET /api/v1/patients` — List assigned or active break-glass patients with access metadata (`can_approve`, `expires_at`, `access_source`, `break_glass_active`, `summary_status`).
  - `GET /api/v1/patients/{patient_id}` — Clinical overview, resource counts, and encounters (`404` if unauthorized/unassigned/expired).
  - `GET /api/v1/patients/{patient_id}/resources` — Paginated latest FHIR resources (`?type=&encounter_id=&limit=&offset=`).
  - `GET /api/v1/patients/{patient_id}/resources/{resource_type}/{resource_id}` — Specific/latest FHIR resource with decoded `DocumentReference` text (`?version=`).
  - `GET /api/v1/patients/{patient_id}/documents` — Document links with stale-source detection.
  - `GET /api/v1/patients/{patient_id}/summary/latest` & `GET /api/v1/patients/{patient_id}/summaries` — Read existing saved clinical summaries (`Cache-Control: no-store`).
- **Break-glass PHI Access Workflow** (`src/auth/phi_service.py`, `src/api/phi_requests.py`, `src/api/admin/phi.py`):
  - Doctor endpoints: `POST /api/v1/phi-requests`, `GET /api/v1/phi-requests`, `GET /api/v1/phi-requests/pending`, `GET /api/v1/phi-requests/doctor`, `POST /api/v1/phi-requests/{id}/decision`, `POST /api/v1/phi-requests/{id}/revoke`.
  - Admin endpoints: `POST /api/v1/admin/phi-requests`, `GET /api/v1/admin/phi-requests`, `GET /api/v1/admin/phi-requests/{id}`, `POST /api/v1/admin/phi-requests/{id}/approve`, `POST /api/v1/admin/phi-requests/{id}/reject`, `POST /api/v1/admin/phi-requests/{id}/decision`, `POST /api/v1/admin/phi-requests/{id}/revoke`, `GET /api/v1/admin/phi-requests/{id}/scope` (Zero-PHI metadata scope excluding `raw`).
- **Admin Governance & Zero-PHI Audit APIs** (`src/api/admin/users.py`, `src/api/admin/audit.py`, `src/api/admin/ingest.py`):
  - Users: `GET /api/v1/admin/users`, `GET /api/v1/admin/users/{id}`, `POST /api/v1/admin/users`, `PATCH /api/v1/admin/users/{id}` (self-lock & sole-admin protection, `token_version` invalidation), `POST /api/v1/admin/users/{id}/revoke-sessions`.
  - Assignments & Four-Eyes Rule: `GET /api/v1/admin/patient-options`, `GET /api/v1/admin/assignments`, `POST /api/v1/admin/assignments`, `PATCH /api/v1/admin/assignments/{id}` (atomic conditional update), `DELETE /api/v1/admin/assignments/{id}`.
  - Zero-PHI Audit & Ingest: `GET /api/v1/admin/audit-logs` (filters: `q`, `user_id`, `action`, `result`, `resource`, `anomaly_only`, `from_ts`, `to_ts` + allowlist detail sanitization), `GET /api/v1/admin/audit-logs/{id}`, `GET /api/v1/admin/ehr/ingest-runs`.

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
& "C:\Program Files\Python313\python.exe" -m pytest tests/ --basetemp=.pytest_tmp -v
```

Run linter:
```powershell
& "C:\Program Files\Python313\python.exe" -m ruff check .
```

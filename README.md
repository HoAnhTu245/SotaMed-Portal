# SotaMed Portal

**SotaMed Portal** is a clean-room clinical summary and governance web application authored by `HoAnhTu245` (`hoanhtu30112005@gmail.com`).

For the full technical blueprint, database schema, API contracts, and AI/OCR pipeline specifications, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Milestone 1–3 Scope (Implemented)

### Milestone 1 — Foundation, Models, Seed & Auth
- Repository hygiene and environment configuration (`.gitignore`, `.env.example`, `requirements.txt`, `pyproject.toml`).
- Configuration and UTC-safe SQLAlchemy 2.x database layer (`src/config.py`, `src/db.py`) supporting PostgreSQL 16 (`NullPool`) and SQLite.
- Complete ORM models and append-only database triggers (`src/auth/models.py`, `src/ehr/models.py`, `src/summary/cache.py`, `src/assistant/conversation.py`, `src/assistant/blocks.py`, `src/ocr/store.py`).
- Idempotent seed runner (`src/seed.py`, `src/auth/seed.py`) populating demo accounts (`admin`, `bs.hang`, `bs.trang`, `bs.duc`) and synthetic patients `SYN-001`..`SYN-010`.
- JWT authentication (`/api/v1/auth/login`, `/api/v1/auth/logout`, `/api/v1/me`, `/api/v1/auth/me`), RBAC guards, and Zero-PHI audit logging with `ANOMALY_BURST` detection.

### Milestone 2 — Clinical EHR Read APIs, Break-glass PHI Workflow & Admin Governance
- **Doctor EHR Read APIs** (`src/ehr/`): `GET /api/v1/patients`, `/patients/{id}`, `/patients/{id}/resources`, `/patients/{id}/resources/{type}/{rid}`, `/patients/{id}/documents`, `/patients/{id}/summary/latest`, `/patients/{id}/summaries`.
- **Break-glass PHI Access Workflow** (`src/auth/phi_service.py`, `src/api/phi_requests.py`, `src/api/admin/phi.py`): Doctor requests, approving-doctor decisions, Admin approvals/rejections/revocations, lazy UTC expiration, and Zero-PHI metadata `/scope`.
- **Admin Governance & Zero-PHI Audit** (`src/api/admin/users.py`, `src/api/admin/audit.py`, `src/api/admin/ingest.py`): User lifecycle, four-eyes assignments, atomic conditional `PATCH`, whitelist-sanitized audit logs, and ingest runs.

### Milestone 3 — AI Clinical Summarization, Assistant Q&A, External Rx OCR & Admin AI Jobs
- **Shared Guardrails & LLM/Vision Adapter** (`src/core/guardrails.py`, `src/services/llm.py`):
  - Configurable OpenAI-compatible HTTP adapter (`OPENAI_API_KEY`, `OPENAI_BASE_URL`, `MODEL_GENERATE`, `ASSISTANT_MODEL`, `OCR_RX_MODEL`) with deterministic offline mock fallback when no external key is set.
  - Safe `classify_llm_error()` mapping failures to standardized `error_code` and Zero-PHI `error_summary` (never leaking PHI or raw tracebacks).
- **AI Clinical Summarization** (`src/summary/cache.py`, `src/summary/pipeline.py`, `src/api/summary.py`, `src/api/summary_edits.py`):
  - `POST /api/v1/patients/{patient_id}/summary` — Generates 6-block summary (`summary_llm_cache` SHA-256 caching, `AiJob` + `PatientSummary` lifecycle).
  - `GET /api/v1/patients/{patient_id}/summary/{section}` — Reads individual sections (`overview`, `labs`, `medications`, `history`, `last_visit`, `block_status`, `attention`).
  - `PATCH /api/v1/summaries/{summary_id}` & `POST /api/v1/summaries/{summary_id}/confirm` — HITL edits (Locked Labs & Source Authority rules) and confirmation.
- **Clinical Assistant Q&A** (`src/assistant/service.py`, `src/assistant/blocks.py`, `src/assistant/conversation.py`, `src/api/assistant.py`):
  - `POST /api/v1/patients/{patient_id}/assistant`, `GET/DELETE /api/v1/patients/{patient_id}/assistant/history` (24h TTL purge), and HMAC-verified `GET/PUT/DELETE /api/v1/patients/{patient_id}/assistant/block`.
- **External Prescription OCR** (`src/ocr/checks.py`, `src/ocr/reader.py`, `src/api/external_rx.py`):
  - `GET /api/v1/patients/{patient_id}/external-rx`, `POST .../external-rx/scan` (JPEG SOF <= 3 MB validation, daily cap `OCR_RX_DAILY_LIMIT`), `POST .../external-rx`, `DELETE .../external-rx/{rx_id}`.
- **Admin AI Jobs Monitoring & Retry** (`src/api/admin/ai_jobs.py`):
  - `GET /api/v1/admin/ai-jobs/stats`, `GET /api/v1/admin/ai-jobs`, `GET /api/v1/admin/ai-jobs/{job_id}`, `POST /api/v1/admin/ai-jobs/{job_id}/retry` (10-minute stale job reconciliation, 6-guard eligibility check, row-locked synchronous retry, strictly Zero-PHI).

## Key Milestone 3 Configuration Variables (`.env.example`)
- `SUMMARY_LLM_MODE` (`cache_only` | `off` | `live`), `SUMMARY_LLM_CACHE`, `SUMMARY_WAIT_SECONDS`, `SUMMARY_FAULT`
- `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `MODEL_GENERATE`, `ASSISTANT_MODEL`, `ASSISTANT_HISTORY_TTL_HOURS`
- `OCR_RX_ENABLED`, `OCR_RX_MODEL`, `OCR_RX_DAILY_LIMIT`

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

# SotaMed Portal

**SotaMed Portal** is a clean-room clinical summary and governance web application authored by `HoAnhTu245` (`hoanhtu30112005@gmail.com`).

For the full technical blueprint, database schema, API contracts, and AI/OCR pipeline specifications, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Complete Scope (Milestones 1–5 Implemented)

### Backend (Milestones 1–3)
- **Foundation, Models & Seed** (`src/config.py`, `src/db.py`, `src/auth/models.py`, `src/ehr/models.py`, `src/seed.py`): UTC-safe SQLAlchemy 2.x layer (PostgreSQL 16 + SQLite), append-only triggers on `audit_log` & `fhir_resources`, idempotent seeding for demo accounts and synthetic patients `SYN-001`..`SYN-010`.
- **Auth, RBAC & Break-glass PHI** (`src/auth/`, `src/api/phi_requests.py`, `src/api/admin/phi.py`): HS256 JWT with `token_version` invalidation, `require_patient_access`, break-glass request/approval/revocation workflow, and Zero-PHI `/scope`.
- **EHR Read & Admin Governance** (`src/ehr/`, `src/api/admin/`): Patient & FHIR resource read APIs, user lifecycle, four-eyes assignments, whitelist-sanitized audit logs (`ANOMALY_BURST`), and ingest runs.
- **AI Summary, Assistant Q&A, External Rx OCR & Admin AI Jobs** (`src/summary/`, `src/assistant/`, `src/ocr/`, `src/services/llm.py`, `src/api/admin/ai_jobs.py`): 6-block summary pipeline with SHA-256 caching & HITL confirmation, grounded Assistant Q&A + HMAC-signed `CustomBlock`, masked external Rx OCR ingestion, and Admin AI job diagnostics/stale reconciliation/retry.

### Frontend (Milestones 4–5)
- **Design System & Unified Post-Login Shell** (`frontend/src/styles/tokens.css`, `frontend/src/styles/globals.css`, `frontend/src/components/`):
  - Next.js 16 App Router, React 19, TypeScript, Tailwind CSS 3.4, WCAG AA Light/Dark theme engine (`sessionStorage` key `sotamed-theme`), responsive layout (`400px`–`1440px`), and `>= 44px` touch targets.
  - Shared flat horizontal `BrandLockup` (`SOTAMED`), unified 2-row `PortalAccountFooter`, `ThemeToggle`, and `AuthGuard` (strictly `sessionStorage` auth/session, zero `localStorage`).
- **Doctor Clinical Portal** (`/patients`, `/patients/phi-approvals`, `/patients/[id]`):
  - Patient workspace with accent-folded search, effective access metadata, break-glass request modal & approval queue.
  - Clinical summary generation/edit/confirmation, EHR timeline & documents viewer, grounded Clinical Assistant Q&A + signed `CustomBlock`, and client-side `Tesseract.js` + Canvas 2D `MaskEditor` for external prescriptions.
- **Admin Governance Portal** (`/admin`, `/admin/users`, `/admin/users/[id]`, `/admin/phi-requests`, `/admin/ai-jobs`, `/admin/audit-logs`):
  - Zero-PHI governance overview, user lifecycle & four-eyes assignment management, break-glass PHI management + live metadata `/scope` inspection, AI job monitoring + 3-step failure diagnostics + synchronous retry, and filterable Audit Log (`ANOMALY_BURST` alerts) + EHR ingest run history.

## Local Setup (Windows)

### 1. Backend (FastAPI + SQLite / PostgreSQL)
1. Copy `.env.example` to `.env` (never commit `.env`), and for local SQLite development set:
   ```ini
   DATABASE_URL=sqlite:///./data/app.db
   ```
2. Seed the database (idempotent):
   ```powershell
   & "C:\Program Files\Python313\python.exe" -m src.seed
   ```
3. Start the FastAPI server:
   ```powershell
   & "C:\Program Files\Python313\python.exe" -m uvicorn src.main:app --reload --port 8000
   ```

### 2. Frontend (Next.js 16)
1. Copy `frontend/.env.local.example` to `frontend/.env.local`.
2. Install packages and start the development server (or build production bundle):
   ```powershell
   cd frontend
   npm.cmd install
   npm.cmd run dev
   ```
   Open [http://localhost:3000](http://localhost:3000).

## Demo Accounts (Development Seed)
Default password: `Demo@123` (configurable via `SEED_PASSWORD` in `.env`):

| Username | Full Name | Role | Assigned Patients | `can_approve` |
|---|---|---|---|---|
| `admin` | Quản trị viên | `ADMIN` | — | — |
| `bs.hang` | BS. Hằng | `DOCTOR` | `SYN-001`..`SYN-010` | `True` |
| `bs.trang` | BS. Trang | `DOCTOR` | `SYN-004`..`SYN-008` | `True` |
| `bs.duc` | BS. Đức | `DOCTOR` | `SYN-009`..`SYN-010` (`SYN-001` expired) | `False` |

## Verification Commands

### Backend
```powershell
& "C:\Program Files\Python313\python.exe" -m ruff check .
& "C:\Program Files\Python313\python.exe" -m pytest tests/ --basetemp=.pytest_tmp -v
```

### Frontend
```powershell
cd frontend
npx.cmd tsc --noEmit --incremental false
npm.cmd run lint
node --test 'tests/*.test.mjs'
npm.cmd run build
```

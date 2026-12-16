# SotaMed Portal

**SotaMed Portal** is a clean-room clinical summary and governance web application authored by `HoAnhTu245` (`hoanhtu30112005@gmail.com`).

For the full technical blueprint, database schema, API contracts, and AI/OCR pipeline specifications, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Milestone 1–4 Scope (Implemented)

### Backend (Milestones 1–3)
- **Foundation, Models & Seed** (`src/config.py`, `src/db.py`, `src/auth/models.py`, `src/ehr/models.py`, `src/seed.py`): UTC-safe SQLAlchemy 2.x layer (PostgreSQL 16 + SQLite), append-only triggers on `audit_log` & `fhir_resources`, idempotent seeding for demo accounts and synthetic patients `SYN-001`..`SYN-010`.
- **Auth, RBAC & Break-glass PHI** (`src/auth/`, `src/api/phi_requests.py`, `src/api/admin/phi.py`): HS256 JWT with `token_version` invalidation, `require_patient_access`, break-glass request/approval/revocation workflow, and Zero-PHI `/scope`.
- **EHR Read & Admin Governance** (`src/ehr/`, `src/api/admin/`): Patient & FHIR resource read APIs, user lifecycle, four-eyes assignments, whitelist-sanitized audit logs (`ANOMALY_BURST`), and ingest runs.
- **AI Summary, Assistant Q&A, External Rx OCR & Admin AI Jobs** (`src/summary/`, `src/assistant/`, `src/ocr/`, `src/services/llm.py`, `src/api/admin/ai_jobs.py`): 6-block summary pipeline with SHA-256 caching & HITL confirmation, grounded Assistant Q&A + HMAC-signed `CustomBlock`, masked external Rx OCR ingestion, and Admin AI job diagnostics/stale reconciliation/retry.

### Frontend — Design System, Unified Shell & Doctor Clinical Portal (Milestone 4)
- **Scaffold & Theme Engine** (`frontend/`): Next.js 16 App Router, React 19, TypeScript, Tailwind CSS 3.4, WCAG AA Light/Dark semantic tokens (`frontend/src/styles/tokens.css`, `frontend/src/styles/globals.css`).
- **Session, Formatting & Client-Side Privacy** (`frontend/src/lib/`):
  - `auth.ts` & `api.ts`: In-memory + `sessionStorage` auth & patient cache (zero `localStorage`), automatic cleanup/redirect on `401`/`403`/`404`.
  - `format.ts`: Vietnamese `UTC+7` (`Asia/Ho_Chi_Minh`) formatting with timezone-safe `DATE_ONLY` handling.
  - `deid-image.ts`, `deid-reader.ts`, `image-quality.ts`, `external-rx.ts`, `external-rx-rules.ts`: Offline `Tesseract.js` Vietnamese PII detection, Laplacian sharpness check (`< 40`), Canvas 2D interactive redaction (`MaskEditor`), and upload/save rules.
- **Login, Unified Shell & Doctor Portal** (`frontend/src/app/`, `frontend/src/components/`):
  - `/login`: Vietnamese split showcase login wired to `/api/v1/auth/login` and `/api/v1/auth/me`.
  - `BrandLockup`, `PortalAccountFooter`, `ThemeToggle`, `DoctorShell`: Flat horizontal `SOTAMED` sidebar lockup, unified 2-row account footer, responsive `400px`–`1440px` layout with `>= 44px` touch targets.
  - `/patients`, `/patients/phi-approvals`, `/patients/[id]`: Patient list, break-glass request modal, approval queue, clinical summary viewer/editor/confirm, records & documents viewer, Clinical Assistant Q&A + CustomBlock, and External Rx OCR `MaskEditor`.

## Local Setup (Windows)

### Backend
1. Copy `.env.example` to `.env` (never commit `.env`), and set `DATABASE_URL=sqlite:///./data/app.db` for local SQLite development.
2. Seed the database (idempotent):
   ```powershell
   & "C:\Program Files\Python313\python.exe" -m src.seed
   ```
3. Run the FastAPI server:
   ```powershell
   & "C:\Program Files\Python313\python.exe" -m uvicorn src.main:app --reload --port 8000
   ```

### Frontend
1. Copy `frontend/.env.local.example` to `frontend/.env.local`.
2. Install packages and start the Next.js development server (copies offline Tesseract assets automatically via `predev`):
   ```powershell
   cd frontend
   npm.cmd install
   npm.cmd run dev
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

### Backend
```powershell
& "C:\Program Files\Python313\python.exe" -m pytest tests/ --basetemp=.pytest_tmp -v
& "C:\Program Files\Python313\python.exe" -m ruff check .
```

### Frontend
```powershell
cd frontend
npx.cmd tsc --noEmit --incremental false
npm.cmd run lint
node --test 'tests/*.test.mjs'
```

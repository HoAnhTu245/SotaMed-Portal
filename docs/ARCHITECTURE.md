# SotaMed Portal — Clean-Room Technical Blueprint

> **Purpose:** Self-contained, clean-room technical specification for building the **SotaMed** Clinical Summary & Governance Portal from scratch. Every schema, state transition, API contract, AI/OCR pipeline, UI rule, and test scenario in this document is derived directly from verified source implementations and stripped of all legacy organizational or cohort-specific identifiers.

---

## 1. Tech Stack & Folder Architecture

### 1.1 Backend Stack & Dependencies (`requirements.txt`)
- **Runtime & Web Framework:** Python 3.11+, `fastapi>=0.141.0`, `uvicorn[standard]>=0.34.0`, `pydantic>=2.13.0`, `pydantic-settings>=2.7.0`, `python-dotenv>=1.0.0`.
- **Database & Persistence:** `sqlalchemy>=2.0.0`, `psycopg[binary]>=3.2.0` (PostgreSQL 16 + `pgvector>=0.3.0`), SQLite supported for local development and isolated `pytest` runs. Schema creation runs via `Base.metadata.create_all(...)` in `src/seed.py` (with lazy `create_all` guards on derived/feature tables).
- **Database Pooling Rule (`src/db.py`):**
  - PostgreSQL uses `poolclass=NullPool` and `connect_args={"connect_timeout": 3, "prepare_threshold": None}` so serverless/multi-worker deployments work cleanly behind a PgBouncer/Supabase transaction pooler (port 6543).
  - `release_connection(session)` commits active transactions before slow LLM or OCR network calls so DB connections are never held idle during multi-second inference.
- **Object Storage:** `boto3>=1.35.0` (S3-compatible private bucket for rendered clinical PDF forms, delivered via `presigned` URLs or HMAC-signed `proxy` routes).
- **Authentication & Security:** `pyjwt>=2.10.0` (HS256), `bcrypt>=4.2.0` (strict 72-byte UTF-8 password validation).
- **AI & Orchestration:** `langchain>=1.4.0`, `langgraph>=1.2.0`, `langchain-openai>=1.6.0`, `langchain-anthropic>=1.7.0`, `langchain-google-genai>=4.4.0`, `google-api-core>=2.0`, `openai` SDK (used directly for OCR vision calls so prescription images bypass external trace loggers), `numpy>=2.0` (BM25 document retrieval).
- **Document Export & Tooling:** `reportlab>=4.2` (A4 Vietnamese PDF export requiring TTF serif fonts such as Times New Roman / Liberation Serif / DejaVu Serif), `ruff>=0.8.0`, `pytest>=8.0.0`, `pytest-asyncio>=0.24.0`, `httpx>=0.28.0`, `pyyaml>=6.0`.

### 1.2 Frontend Stack & Dependencies (`frontend/package.json`)
- **Framework & Language:** Next.js `16.4.6` (App Router), React `19.3.0`, TypeScript `5.7.2`, Tailwind CSS `3.4.17` (`postcss`, `autoprefixer`).
- **Client-Side OCR & Privacy Masking:** `tesseract.js` `7.0.0`, `@tesseract.js-data/vie` `1.0.0`. A `predev`/`prebuild` script (`scripts/copy-tesseract.mjs`) copies the worker, WASM core, and Vietnamese traineddata into `public/tesseract/` so zero external CDN calls occur at runtime.
- **Tooling & Deployment:** `eslint` `9.39.1`, `eslint-config-next` `16.4.1`, optional `@opennextjs/cloudflare` / `wrangler`.

### 1.3 Folder Architecture

```text
sotamed-portal/
├── .env.example
├── requirements.txt
├── src/
│   ├── main.py                      # FastAPI app, CORS, global auth dependency, lifespan janitor, /health
│   ├── config.py                    # Pydantic Settings, production JWT secret validation
│   ├── db.py                        # Lazy Engine, NullPool for Postgres, release_connection(), check_db()
│   ├── seed.py                      # Schema bootstrap, FHIR ingest, demo users/assignments, sample AiJob rows
│   ├── core/
│   │   ├── guardrails.py            # Shared prompt-injection / output guardrails
│   │   └── prompts.py               # Markdown prompt loader
│   ├── services/
│   │   └── llm.py                   # Cascade LLM router (classify/generate/judge), wait_budget(), summary block guard
│   ├── auth/
│   │   ├── models.py                # Role, User, DoctorPatient, AuditLog (+PG trigger), UsageTelemetry, PhiAccessRequest, AiJob, PatientSummary
│   │   ├── deps.py                  # get_current_user, require_role, require_patient_access, lock_user_events, audit()
│   │   ├── routes.py                # /auth/login, /auth/logout, /me
│   │   ├── schemas.py               # Auth, Admin, PHI, AI Job, Audit schemas & ALLOWED_PHI_RESOURCES
│   │   ├── security.py              # bcrypt hashing, timing-safe dummy_hash, HS256 JWT with token_version
│   │   └── seed.py                  # Demo users & doctor-patient assignments
│   ├── ehr/
│   │   ├── models.py                # IngestRun, Patient, FhirResource (+PG trigger), Document, DocumentSource
│   │   ├── schemas.py               # PatientOut, PatientListItem, PatientDetail, ResourceOut, ResourceDetail, IngestRunOut
│   │   ├── repository.py            # Strictly patient_id-scoped FHIR queries (no cross-patient reads)
│   │   ├── ingest.py                # FHIR R4 collection Bundle validator & append-only importer
│   │   ├── documents.py             # Base64 text/plain & text/html DocumentReference decoder
│   │   └── pdf_store.py             # S3Store (boto3) + manifest uploader
│   ├── summary/
│   │   ├── schemas.py               # HistoryBlock, LastVisitBlock, SourceRef, DataIssue, Excerpt
│   │   ├── cache.py                 # summary_llm_cache ORM table + SHA-256 key helpers
│   │   ├── attention.py             # Clinical alert rules (severe hypoglycemia, post-visit acute, non-adherence, overdue labs)
│   │   ├── blocks/                  # Deterministic structured blocks (overview.py, labs.py, schemas.py)
│   │   ├── history/                 # Agent v2 pipeline (api.py, pipeline.py, chunks.py, deid.py, extract.py, write.py, review_conditions.py, medstate.py, block_status.py, fallback.py)
│   │   ├── last_visit/              # Last visit extraction & narrative builder
│   │   └── export/                  # document.py, fhir.py (IPS Document Bundle), pdf.py (ReportLab A4)
│   ├── assistant/
│   │   ├── service.py               # ask() entry point, input guards, identity/social shortcuts, fallback_reply()
│   │   ├── graph.py                 # LangGraph ReAct harness (agent <-> tools -> check -> END)
│   │   ├── guard.py                 # Input/output prompt-injection & cross-patient guard, <du_lieu_ho_so> wrapper
│   │   ├── privacy.py               # Masker (patient identifiers, honorifics, phones, DOB, address, CCCD, email)
│   │   ├── check.py                 # Sentence-level [S#] citation, number, medication & advice verifier + autofix/finalize
│   │   ├── polish.py                # Optional LLM editor + deterministic preservation checks
│   │   ├── blocks.py                # AssistantBlock table + HMAC signing/verification for CustomBlock
│   │   ├── conversation.py          # AssistantExchange table + 24h TTL purge
│   │   ├── llm_tracking.py          # AssistantError taxonomy & LlmInvocation tracker
│   │   └── tools/                   # Read-only clinical tools + tra_loi, hoi_lai, tao_bieu_do, tao_bang, de_xuat_sua
│   ├── ocr/
│   │   ├── store.py                 # RxScan, ExternalRx tables + advisory/SQLite schema lock
│   │   ├── checks.py                # JPEG SOF parser, image size check, same_name/near_name, facility_accents, parse_date
│   │   └── reader.py                # OpenAI Vision structured output client + provider error mapping
│   └── api/
│       ├── patients.py              # Doctor patient list, detail, resources
│       ├── summary.py               # 6 summary section getters, POST /summary, PATCH /summaries/{id}, POST /confirm
│       ├── summary_edits.py         # DoctorEdits Pydantic schema & locked-labs/source validation
│       ├── summary_export.py        # Confirmed-only PDF & FHIR R4 export
│       ├── summary_schemas.py       # SummaryPayload, SummaryView, BlockStatus, payload upgrade
│       ├── records.py               # /records & /records/since-summary fallback views
│       ├── documents.py             # Document link lookup, presigned/HMAC-proxy PDF delivery
│       ├── assistant.py             # /assistant, /assistant/stream (SSE), /assistant/history, /assistant/block
│       ├── external_rx.py           # /external-rx/scan & CRUD
│       ├── phi_requests.py          # Doctor PHI approval queue, decision, revoke
│       ├── telemetry.py             # /telemetry/events ingestion, rate limit, aggregation
│       ├── llm_jobs.py              # record_llm_job() helper for ASSISTANT_CHAT & EXTERNAL_RX_OCR
│       ├── demo.py                  # /demo/llm-outage toggle (non-production only)
│       └── admin/                   # Admin router: telemetry.py, ai_jobs.py, phi.py, users.py, audit.py, ingest.py
└── frontend/
    ├── scripts/copy-tesseract.mjs   # Copies Tesseract worker/WASM/vie traineddata to public/tesseract/
    ├── src/
    │   ├── app/
    │   │   ├── layout.tsx, tokens.css, globals.css
    │   │   ├── page.tsx             # Auth redirector (/login, /patients, /admin)
    │   │   ├── login/page.tsx       # Split showcase + interactive login card
    │   │   ├── patients/            # Doctor portal layout, patient list, summary, records, since-summary, phi-approvals
    │   │   └── admin/               # Admin portal layout, overview, users, phi-requests (+scope), ai-jobs, audit-logs
    │   ├── components/
    │   │   ├── AuthGuard.tsx, BrandLockup.tsx, LogoMark.tsx, PortalAccountFooter.tsx, ThemeToggle.tsx
    │   │   ├── DoctorShell.tsx, DoctorWorkspace.tsx, PatientList.tsx, PatientView.tsx, DoctorPhiApprovals.tsx
    │   │   ├── summary/, summary-editor/, records/, assistant/, external-rx/, admin/
    │   └── lib/
    │       ├── api.ts, auth.ts, format.ts, telemetry.ts, active-dwell.ts, visible-polling.ts
    │       ├── deid-image.ts, deid-reader.ts, image-quality.ts, external-rx.ts, external-rx-rules.ts
    │       ├── admin-source.ts, admin-analytics.ts, admin-errors.ts, audit-observability.ts, phi-scope-guard.ts
    └── tests/                       # Node unit tests (*.test.mjs) + Playwright smoke tests (tests/browser/*.smoke.mjs)
```

### 1.4 Environment Variables
#### Backend (`.env.example`)
```ini
# ---- App ----
APP_NAME=SotaMed Portal
APP_ENV=development                  # development | production | test
APP_HOST=0.0.0.0
APP_PORT=8000
LOG_LEVEL=INFO                       # DEBUG | INFO | WARNING | ERROR
CORS_ORIGINS=http://localhost:3000

# ---- Security ----
JWT_SECRET=dev-only-change-me-please-32-bytes!  # Production MUST use >= 32 chars != default
JWT_EXPIRE_MINUTES=60
SEED_PASSWORD=Demo@123               # Dev seed only

# ---- Database ----
DATABASE_URL=postgresql+psycopg://ehr:ehr@localhost:5432/ehr
# SQLite dev fallback: sqlite:///./data/app.db

# ---- LLM Cascade Router ----
LLM_PROVIDER=openai                  # openai | google
OPENAI_API_KEY=
OPENAI_BASE_URL=
GOOGLE_API_KEY=
MODEL_CLASSIFY=gpt-4o-mini
MODEL_GENERATE=gpt-4o
MODEL_JUDGE=gpt-4o-mini              # Must differ from MODEL_GENERATE for evals
LLM_TEMPERATURE=0.7
LLM_REASONING_EFFORT=none            # none | minimal | low | medium | high

# ---- Summary Pipeline ----
SUMMARY_LLM_MODE=cache_only          # cache_only | off | live
SUMMARY_WAIT_SECONDS=20
SUMMARY_REASONING_EFFORT=none
SUMMARY_LLM_CACHE=true
SUMMARY_PROMPT_CACHE=default         # default | off | prefix
SUMMARY_SERVICE_TIER=default         # default | flex
AGENT_V2_DEID=true

# ---- Assistant ----
ASSISTANT_MODEL=                     # Empty = falls back to MODEL_GENERATE
ASSISTANT_MAX_STEPS=6
ASSISTANT_REASONING_EFFORT=low
ASSISTANT_HISTORY_TTL_HOURS=24
ASSISTANT_POLISH=true

# ---- External Prescription OCR ----
OCR_RX_ENABLED=false
OCR_RX_MODEL=gpt-4o-mini
OCR_RX_REASONING_EFFORT=low
OCR_RX_DAILY_LIMIT=200

# ---- Object Storage (PDF Forms) ----
S3_ENDPOINT_URL=http://localhost:9000
S3_PUBLIC_URL=
S3_ACCESS_KEY=s3dev
S3_SECRET_KEY=s3dev-secret
S3_BUCKET=ehr-documents
S3_REGION=us-east-1
S3_URL_TTL_SECONDS=300               # 30..3600
PDF_DELIVERY=presigned               # presigned | proxy

# ---- Demo (Ignored when APP_ENV=production) ----
DEMO_MODE=false
SUMMARY_FAULT=                       # extract | history | last_visit | code:<section> | pipeline
```

#### Frontend (`frontend/.env.local.example`)
```ini
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
# Optional same-origin proxy to avoid CORS changes on custom ports:
# NEXT_PUBLIC_API_URL=/api/v1
# API_PROXY_TARGET=http://127.0.0.1:8000/api/v1
NEXT_PUBLIC_USE_FIXTURES=false
NEXT_PUBLIC_PERSIST_SUMMARY_EDITS=false
```

---

## 2. Database Schema & State Machines

All timestamps use timezone-aware UTC (`DateTime(timezone=True)` via `Base.type_annotation_map`). Normalization helpers `utcnow()` and `as_utc()` ensure naive SQLite timestamps are always treated as UTC.

### 2.1 Core Tables, Constraints, Indexes & Triggers

1. **`roles`**
   - `id` (PK, int), `code` (`VARCHAR(20)`, unique: `DOCTOR`, `ADMIN`).
2. **`users`**
   - `id` (PK, int), `username` (`VARCHAR(50)`, unique), `password_hash` (`VARCHAR(100)`), `full_name` (`VARCHAR(100)`), `role_id` (FK `roles.id`), `practitioner_id` (`VARCHAR(50)`, nullable), `is_active` (bool, default `True`), `token_version` (int, default `0`), `created_at` (timestamptz).
3. **`doctor_patient`**
   - `id` (PK, int), `doctor_id` (FK `users.id`, indexed), `patient_id` (FK `patients.id`), `can_approve` (bool, default `False`), `reason` (`VARCHAR(255)`), `granted_by` (FK `users.id`, nullable), `granted_at` (timestamptz), `expires_at` (timestamptz, nullable), `revoked_at` (timestamptz, nullable).
   - **Active Assignment Invariant:** `revoked_at IS NULL AND (expires_at IS NULL OR expires_at > now)`.
4. **`audit_log`** *(Append-only, Zero-PHI)*
   - `id` (PK, int), `ts` (timestamptz, indexed), `user_id` (int, nullable), `action` (`VARCHAR(50)`), `result` (`VARCHAR(20)`: `SUCCESS | DENIED | FAIL`), `patient_id` (`VARCHAR(50)`, nullable), `resource` (`VARCHAR(255)`, nullable), `detail` (`VARCHAR(255)`, nullable).
   - **PostgreSQL Append-Only Trigger (`after_create` DDL):**
     ```sql
     CREATE OR REPLACE FUNCTION audit_log_readonly() RETURNS trigger AS $$
     BEGIN RAISE EXCEPTION 'audit_log is append-only'; END;
     $$ LANGUAGE plpgsql;
     CREATE TRIGGER audit_log_no_change BEFORE UPDATE OR DELETE ON audit_log
     FOR EACH ROW EXECUTE FUNCTION audit_log_readonly();
     ```
5. **`usage_telemetry`**
   - `id` (PK, int), `ts` (timestamptz, indexed), `user_id` (FK `users.id`, indexed), `role` (`VARCHAR(20)`), `view_session_id` (`VARCHAR(64)`, indexed), `idempotency_key` (`VARCHAR(64)`, unique), `event_name` (`VARCHAR(50)`, indexed), `flag` (`VARCHAR(32)`, default `NORMAL`), `result` (`VARCHAR(20)`, default `SUCCESS`), `patient_id` (`VARCHAR(32)`, nullable), `resource` (`VARCHAR(120)`, nullable), `duration_ms` (int, nullable), `time_to_confirm_ms` (int, nullable), `source_open_count` (int, default `0`), `source_duration_ms` (int, default `0`), `block_clicks_json` (`TEXT`, nullable), `missing_pdf_count` (int, default `0`), `error_code` (`VARCHAR(64)`, nullable).
6. **`phi_access_requests`**
   - `id` (PK, int), `incident_code` (`VARCHAR(50)`, indexed), `patient_id` (FK `patients.id`, indexed), `requester_id` (FK `users.id`, indexed), `reason` (`VARCHAR(500)`), `resources_csv` (`VARCHAR(255)`), `duration_minutes` (int, `15..480`), `status` (`VARCHAR(30)`, indexed, default `PENDING_APPROVAL`), `decided_by` (FK `users.id`, nullable), `decision_note` (`VARCHAR(255)`, nullable), `decided_at` (timestamptz, nullable), `expires_at` (timestamptz, nullable), `revoked_at` (timestamptz, nullable), `created_at` (timestamptz).
7. **`ai_jobs`**
   - `id` (PK, int), `job_type` (`VARCHAR(50)`, default `SUMMARY_GENERATION`: `SUMMARY_GENERATION | ASSISTANT_CHAT | EXTERNAL_RX_OCR`), `patient_id` (FK `patients.id`, indexed, nullable), `requested_by` (FK `users.id`, indexed, nullable), `parent_job_id` (FK `ai_jobs.id`, indexed, nullable), `status` (`VARCHAR(20)`, indexed, default `PENDING`), `pipeline_version` (`VARCHAR(50)`, default `summary-v2`), `error_code` (`VARCHAR(64)`, nullable), `error_summary` (`VARCHAR(255)`, nullable), `retryable` (bool, default `False`), `origin_auth_valid` (bool, default `True`), `hitl_status` (`VARCHAR(30)`, default `NOT_APPLICABLE`), `duration_ms` (int, nullable), `started_at` (timestamptz, nullable), `finished_at` (timestamptz, nullable), `created_at` (timestamptz, indexed).
8. **`patient_summaries`**
   - `id` (PK, int), `summary_code` (`VARCHAR(32)`, unique, indexed — formatted `SUM-0001`), `patient_id` (`VARCHAR(32)`, FK `patients.id`, indexed), `schema_version` (`VARCHAR(16)`, default `2.0`), `status` (`VARCHAR(20)`, default `DRAFT`), `payload_json` (`TEXT`), `ai_job_id` (FK `ai_jobs.id`, nullable), `generated_by` (FK `users.id`), `generated_at` (timestamptz), `confirmed_by` (FK `users.id`, nullable), `confirmed_by_name` (`VARCHAR(120)`, nullable), `confirmed_at` (timestamptz, nullable).
9. **`ehr_ingest_runs`**
   - `id` (PK, int), `started_at` (timestamptz), `source_file` (`VARCHAR(255)`), `sha256` (`VARCHAR(64)`, indexed), `patient_id` (`VARCHAR(50)`, nullable), `status` (`VARCHAR(20)`: `ACCEPTED | REJECTED | SKIPPED`), `resource_count` (int), `new_versions` (int), `errors` (JSON/JSONB list of positional strings, max 50, zero PHI).
10. **`patients`**
    - `id` (`VARCHAR(50)`, PK), `full_name` (`VARCHAR(200)`, nullable), `gender` (`VARCHAR(20)`, nullable), `birth_date` (`DATE`, nullable), `last_ingest_run_id` (FK `ehr_ingest_runs.id`, nullable).
11. **`fhir_resources`** *(Append-only clinical source of truth)*
    - Composite PK: `(patient_id [FK patients.id], resource_type [VARCHAR(50)], resource_id [VARCHAR(100)], version_id [INT])`.
    - Columns: `encounter_id` (`VARCHAR(100)`), `effective_at` (timestamptz), `status` (`VARCHAR(50)`), `code_system` (`VARCHAR(255)`), `code` (`VARCHAR(100)`), `code_text` (`VARCHAR(500)`), `last_updated` (timestamptz), `full_url` (`VARCHAR(500)`), `subject_ref` (`VARCHAR(200)`), `subject_mismatch` (bool, default `False`), `raw` (JSONB on Postgres / JSON on SQLite), `ingest_run_id` (FK `ehr_ingest_runs.id`), `ingested_at` (timestamptz).
    - Indexes: `ix_fhir_patient_type (patient_id, resource_type)`, `ix_fhir_patient_effective (patient_id, effective_at)`, `ix_fhir_patient_encounter (patient_id, encounter_id)`.
    - **PostgreSQL Append-Only Trigger:** `fhir_resources_no_change` (`BEFORE UPDATE OR DELETE`) calling `fhir_resources_readonly()`.
12. **`documents`** & **`document_sources`**
    - `documents`: `id` (PK), `patient_id` (FK `patients.id`, indexed), `form_key` (`VARCHAR(50)`), `title` (`VARCHAR(200)`), `effective_at` (timestamptz), `object_key` (`VARCHAR(500)`, unique), `sha256` (`VARCHAR(64)`), `size_bytes` (int), `uploaded_at` (timestamptz).
    - `document_sources`: Composite PK `(document_id [FK documents.id ON DELETE CASCADE], resource_type [VARCHAR(50)], resource_id [VARCHAR(100)])`, `version_id` (int). Index `ix_docsrc_resource (resource_type, resource_id)`.
13. **`summary_llm_cache`**
    - `id` (PK), `section` (`VARCHAR(30)`), `patient_id` (FK `patients.id`, indexed), `input_hash` (`VARCHAR(64)`), `model` (`VARCHAR(100)`), `output` (JSONB/JSON), `created_at` (timestamptz). Unique constraint `uq_summary_llm_cache_key (section, patient_id, input_hash)`.
14. **`assistant_exchanges`**
    - `id` (PK), `patient_id` (`VARCHAR(32)`, FK `patients.id`, indexed), `doctor_id` (int, indexed), `question` (`TEXT`), `reply_json` (`TEXT`), `steps_json` (`TEXT`), `seconds` (float), `created_at` (timestamptz, indexed). Purged on read/write and every 15 min by background janitor when `created_at < now - ASSISTANT_HISTORY_TTL_HOURS`.
15. **`assistant_blocks`**
    - `id` (PK), `patient_id` (`VARCHAR(32)`, FK `patients.id`, indexed), `doctor_id` (int, indexed), `payload_json` (`TEXT`), `created_at` (timestamptz). Unique constraint `uq_assistant_block_owner (patient_id, doctor_id)`.
16. **`external_rx_scans`** & **`external_rx`**
    - `external_rx_scans`: `id` (PK), `patient_id` (`VARCHAR(32)`, FK `patients.id`, indexed), `doctor_id` (int, indexed), `at` (timestamptz, indexed), `status` (`VARCHAR(20)`: `PENDING | OK | HANDWRITTEN | EMPTY | FAIL`), `duration_ms` (int, nullable), `lines` (int), `tokens_in` (int), `tokens_out` (int), `cost_usd` (float), `patient_check` (`VARCHAR(10)`: `match | mismatch | missing`).
    - `external_rx`: `id` (PK), `patient_id` (`VARCHAR(32)`, FK `patients.id`, indexed), `doctor_id` (int, indexed), `scan_id` (int, nullable), `created_at` (timestamptz), `rx_date` (date, nullable), `facility` (`VARCHAR(200)`, nullable), `prescription_code` (`VARCHAR(100)`, indexed, nullable), `patient_confirmed` (bool), `lines_json` (`TEXT`), `deleted_at` (timestamptz, nullable).

### 2.2 Concurrency Locks (PostgreSQL + SQLite Fallback)
- **`lock_user_events(session, user_id)` (`src/auth/deps.py`):**
  - **PostgreSQL:** `SELECT pg_advisory_xact_lock(3501, user_id)` to serialize audit deduplication, burst detection, and telemetry rate-limit checks per user within one transaction.
  - **SQLite:** Acquires in-process `RLock` when using `StaticPool`, then issues a no-op `UPDATE users SET token_version = token_version WHERE id = :user_id` before reading counts to force an immediate SQLite writer lock and prevent read-then-write races.
- **Job Retry & Schema Setup Locks:**
  - `retry_ai_job` uses `SELECT ... FOR UPDATE` on PostgreSQL and a dummy `UPDATE ai_jobs SET status = status WHERE id = :id` write lock on SQLite.
  - `external_rx.ensure_tables` uses `pg_advisory_xact_lock(3502, 1)` on PostgreSQL and `BEGIN IMMEDIATE` on SQLite.

### 2.3 State Machines & Audit Logic

```text
[PHI Access Request]
  PENDING_APPROVAL ──(doctor approve)──▶ ACTIVE (expires_at = now + duration_minutes)
         │                                  ├──(now >= expires_at on read/revoke)──▶ EXPIRED
         ├──(doctor reject)──▶ REJECTED     └──(admin/doctor revoke)──▶ REVOKED
         └──(admin revoke)──▶ REVOKED

[AI Job]
  PENDING / RUNNING ──(pipeline success)──▶ COMPLETED (hitl_status = PENDING_REVIEW -> APPROVED on confirm)
         │
         ├──(pipeline/provider error)──▶ FAILED (retryable=true for SUMMARY_GENERATION)
         └──(>10m elapsed on admin read)──▶ FAILED (error_code=AI_JOB_TIMEOUT, retryable=true for SUMMARY_GENERATION)

[Patient Summary]
  (generate) ──▶ DRAFT (ai_job.hitl_status=PENDING_REVIEW)
                   ├──(confirm)──▶ CONFIRMED (ai_job.hitl_status=APPROVED, exportable PDF/FHIR)
                   └──(PATCH edits)──▶ new DRAFT row (previous snapshot retained; needs re-confirm)
```

- **Users:** Setting `is_active = false` or calling `/auth/logout` increments `token_version += 1`, immediately invalidating all issued JWTs whose `ver` claim no longer matches.
- **Assignments (`DoctorPatient`):**
  - Only active `DOCTOR` users and existing `patients.id` may be assigned.
  - Only one active assignment per `(doctor_id, patient_id)` is allowed (`409 Conflict` otherwise).
  - **Four-Eyes Approval Rule:** An admin cannot set `can_approve=true` (on create or update) for a doctor account that the same admin created (`AuditLog` check for `CREATE_USER` on `user/{doctor_id}` → logs `ACCESS_DENIED` with `reason=self_created_can_approve` and returns `403`).
  - `PATCH /admin/assignments/{id}` uses an atomic conditional `UPDATE ... WHERE revoked_at IS NULL AND (expires_at IS NULL OR expires_at > now) RETURNING` to reject concurrent revocations/expirations with `409`.
- **Audit Log Deduplication, Burst Detection & Sanitization:**
  - **Read Dedup (`SUCCESS` only):** Suppresses duplicate entries for the same `(user_id, action, patient_id, detail)` within `120s` for `PHI_ACCESS` and `30s` for `VIEW_PATIENT`, `VIEW_RECORDS`, `VIEW_SUMMARY`. Computes a stable `read_key=<32-hex sha256>` suffix when burst markers overwrite `detail`.
  - **Burst Detection (`_ACCESS_ACTIONS` = `{VIEW_PATIENT, VIEW_SUMMARY, VIEW_DOCUMENT, PHI_ACCESS}`):** Within a rolling `60s` window per `user_id`, if `distinct_patients > 10` OR `access_count + 1 > 20`, `detail` is rewritten to `flag=ANOMALY_BURST;patients={p};accesses={c}[;request_id=...;types=...][;read_key=...]` (preserving `doc_type=...` on `VIEW_DOCUMENT`).
  - **Whitelist Sanitization (`_sanitize_audit_detail`):** On admin read, `detail` is split on `;` and only allowlisted `key=value` pairs matching strict regex patterns (`new_job`, `dur_ms`, `ttc_ms`, `steps`, `tools`, `warnings`, `lines`, `uncertain`, `count`, `job`, `tokens`, `target`) or enum choices (`polished`, `patient`, `mask`, `leak`, `status`, `source`, `mode`, `role`, `reason`) are returned. Free text is dropped.
  - **Audit Duration Correlation:** Joins `AiJob.duration_ms` for `GENERATE_SUMMARY`, explicit `dur_ms`/`ttc_ms` tokens, or greedily matches nearest `UsageTelemetry` dwell sessions within `[-5s, +900s]` scoped by `(event_name, user_id, patient_id/reference)`.

---

## 3. Complete Backend API Contract

All `/api/v1/*` routes except `POST /api/v1/auth/login` and signed `GET /api/v1/patients/{id}/documents/{doc_id}/file` require `Authorization: Bearer <jwt>` (`get_current_user` → `401` if missing, expired, inactive user, or `ver != user.token_version`).

### 3.1 Health & Auth

| Method & Path | Guard | Request / Query | Response | Error Codes |
|---|---|---|---|---|
| `GET /health` | Public | — | `{"status":"ok"\|"error","env","db":"ok"\|"down"}` | `503` if DB down |
| `POST /api/v1/auth/login` | Public | `{username, password}` | `{access_token, token_type:"bearer"}` | `401` (constant-time bcrypt `dummy_hash`), `422` |
| `POST /api/v1/auth/logout` | `CurrentUser` | — | `204 No Content` (`token_version += 1`) | `401` |
| `GET /api/v1/me` | `CurrentUser` | — | `UserOut {id, username, full_name, role, practitioner_id, is_active}` | `401` |

### 3.2 Doctor Portal Endpoints (`require_role("DOCTOR")`; `{patient_id}` routes also enforce `require_patient_access` → returns `404` on unassigned/nonexistent patient)

| Method & Path | Request / Query | Response | Business Rules & Error Codes |
|---|---|---|---|
| `GET /api/v1/patients` | — | `list[PatientListItem]` (`summary_status`: `none\|unseen\|confirmed`) | Scoped to `active_assignments(user.id)` |
| `GET /api/v1/patients/{patient_id}` | — | `PatientDetail` (`resource_counts`, `encounters`) | `404` if unauthorized or missing |
| `GET /api/v1/patients/{patient_id}/resources` | `?type=&encounter_id=&limit=100&offset=0` | `list[ResourceOut]` (latest version per resource) | `404`, `422` |
| `GET /api/v1/patients/{patient_id}/resources/{type}/{id}` | `?version=` | `ResourceDetail` (`available_versions`, decoded `content_text`) | Audits `VIEW_RESOURCE`; `404` |
| `GET /api/v1/patients/{patient_id}/summary/latest` | — | `SummaryView` (`Cache-Control: no-store`) | `404` if no saved summary |
| `POST /api/v1/patients/{patient_id}/summary` | — | `201 SummaryView` (`Cache-Control: no-store`) | Creates `AiJob(RUNNING)` & executes synchronously; `503` (`SUMMARY_BLOCK_UNAVAILABLE`), `500` (`SUMMARY_PIPELINE_ERROR`) |
| `GET /api/v1/patients/{patient_id}/summary/{section}` | `section` ∈ `overview\|labs\|medications\|history\|last_visit\|block_status\|attention` | Typed section schema | Audits `VIEW_SUMMARY`; `404` |
| `PATCH /api/v1/summaries/{summary_id}` | `DoctorEdits` | `SummaryView` (new `DRAFT` row) | `404`, `409` if newer summary exists, `422` if `labs` modified, unknown source, or >2 MB |
| `POST /api/v1/summaries/{summary_id}/confirm` | — | `SummaryView` (`status.state = CONFIRMED`) | Idempotent; updates linked `AiJob.hitl_status=APPROVED`; audits `CONFIRM_SUMMARY`; `404` |
| `GET /api/v1/summaries/{summary_id}/export.pdf` | — | `application/pdf` attachment | Only `CONFIRMED` (`409` if `DRAFT`); audits `EXPORT_SUMMARY`; `500` if font missing |
| `GET /api/v1/summaries/{summary_id}/export.fhir` | — | `application/fhir+json` IPS `Bundle(document)` | Only `CONFIRMED` (`409` if `DRAFT`); audits `EXPORT_SUMMARY` |
| `GET /api/v1/patients/{patient_id}/records` | `?q=&group=&since=` | `RecordsView` (`first_date`, `last_date`, `groups`, `documents`) | Zero-LLM keyword search on decoded FHIR sources + Vietnamese abbreviation expansion; audits `VIEW_RECORDS` |
| `GET /api/v1/patients/{patient_id}/records/since-summary` | — | `SinceSummaryView` (`summary`, `cutoff`, `documents`) | `404` if no prior summary; audits `VIEW_RECORDS` |
| `GET /api/v1/patients/{patient_id}/documents` | `?resource_type=&resource_id=&version_id=` | `list[DocumentLink]` (`id, title, form_key, effective_at, stale`) | Filters to exact `version_id` when printed |
| `GET /api/v1/patients/{patient_id}/documents/{doc_id}/url` | — | `DocumentUrl {url, expires_in}` | Presigned S3 URL or HMAC proxy URL; audits `VIEW_DOCUMENT` |
| `GET /api/v1/patients/{patient_id}/documents/{doc_id}/file` | `?exp=&sig=` (no Bearer) | `application/pdf` (`inline`) | `PDF_DELIVERY=proxy`; `403` if expired/bad HMAC, `404` |
| `POST /api/v1/patients/{patient_id}/assistant` | `{question, history[]}` | `AssistantReply` (`no-store`) | Audits `ASSISTANT_QUERY`, logs `AiJob(ASSISTANT_CHAT)`; `503` on uncaught error |
| `POST /api/v1/patients/{patient_id}/assistant/stream` | `{question, history[]}` | `text/event-stream` (`step`, `reply`, `error`) | Runs worker thread with own SQLAlchemy session |
| `GET /api/v1/patients/{patient_id}/assistant/history` | — | `list[ExchangeView]` (<= 50 within TTL) | Purges expired exchanges first |
| `DELETE /api/v1/patients/{patient_id}/assistant/history` | — | `204 No Content` | Audits `CLEAR_ASSISTANT_HISTORY` |
| `GET /api/v1/patients/{patient_id}/assistant/block` | — | `BlockView {block \| null}` | Scoped to `(patient_id, current_doctor_id)` |
| `PUT /api/v1/patients/{patient_id}/assistant/block` | `{block, token, replace}` | `BlockView` | Verifies HMAC `token`; `403` bad token, `409` if exists & `replace=false` |
| `DELETE /api/v1/patients/{patient_id}/assistant/block` | — | `204 No Content` | `404` if no block |
| `GET /api/v1/patients/{patient_id}/external-rx` | — | `list[ExternalRxOut]` | `404` if `OCR_RX_ENABLED=false` |
| `POST /api/v1/patients/{patient_id}/external-rx/scan` | `ScanRequest` | `ScanResult` (`no-store`) | `404` disabled, `422` (`IMAGE_TOO_LARGE`/`NON_JPEG`/`INVALID_IMAGE`/`HANDWRITTEN`/`EMPTY`), `429` (`DAILY_LIMIT`), `503` (`OCR_MISSING_API_KEY`/`OPENAI_*`/`OCR_INTERNAL`) |
| `POST /api/v1/patients/{patient_id}/external-rx` | `SaveRequest` | `201 ExternalRxOut` | `409` duplicate code unconfirmed; `422` future date, `[?]`, invalid `scan_ids`, unconfirmed patient mismatch/missing |
| `DELETE /api/v1/patients/{patient_id}/external-rx/{rx_id}` | — | `204 No Content` | Soft-delete by owner doctor only; `404` otherwise |
| `GET /api/v1/phi-requests/pending` | `DOCTOR` (`can_approve`) | `list[PhiRequestOut]` | `403` for non-DOCTOR |
| `GET /api/v1/phi-requests/doctor` | `?status=&limit=50` | `list[PhiRequestOut]` | Lazily expires overdue `ACTIVE` requests; `403` for non-DOCTOR |
| `POST /api/v1/phi-requests/{request_id}/decision` | `{approve, note}` | `PhiRequestOut` | Requires active assignment with `can_approve=true`; `403`, `404`, `409` |
| `POST /api/v1/phi-requests/{request_id}/revoke` | `{note?}` | `PhiRequestOut` | Requires `can_approve=true`; `403`, `404`, `409` if already expired/inactive |

### 3.3 Telemetry & Demo Endpoints

| Method & Path | Guard | Request / Query | Response | Business Rules & Error Codes |
|---|---|---|---|---|
| `POST /api/v1/telemetry/events` | `DOCTOR \| ADMIN` | `TelemetryEvent` (`extra="forbid", strict=True`) | `201 TelemetryRecorded` or `200 TelemetryDuplicate` | Idempotent via `idempotency_key`; rate limit 30 events / 60s (`429` + `RATE_LIMITED` audit); `RAPID_CONFIRM` (<5000ms) triggers audit; `403`, `422` |
| `GET /api/v1/demo/llm-outage` | `CurrentUser` | — | `{llm_outage: bool}` | `404` unless `DEMO_MODE=true` and `APP_ENV != production` |
| `POST /api/v1/demo/llm-outage` | `CurrentUser` | `{llm_outage: bool}` | `{llm_outage: bool}` | Clears summary RAM cache on toggle; `404` if disabled |

### 3.4 Admin Portal Endpoints (`prefix="/api/v1/admin"`, `require_role("ADMIN")` → `403` for non-ADMIN)

| Method & Path | Request / Query | Response | Business Rules & Error Codes |
|---|---|---|---|
| `GET /users` | `?q=&role=&is_active=&limit=50&offset=0` | `list[UserOut]` | `q` searches username, full_name, practitioner_id, `USR-{id}` |
| `GET /users/{user_id}` | — | `UserOut` | `404` |
| `POST /users` | `UserCreate` (`password` 8..128 chars, <= 72 bytes UTF-8) | `201 UserOut` | `409` duplicate username; `422` bcrypt byte limit; audits `CREATE_USER` |
| `PATCH /users/{user_id}` | `{is_active: bool}` | `UserOut` | `400` self-lock; deactivating increments `token_version`; audits `UPDATE_USER_STATUS` |
| `GET /patient-options` | `?q=` | `list[AdminPatientOptionOut]` | Zero-PHI patient IDs + active doctor usernames & approvers |
| `GET /assignments` | `?doctor_id=&patient_id=&active_only=&limit=100&offset=0` | `list[AssignmentOut]` | Ordered newest first |
| `POST /assignments` | `AssignmentCreate` | `201 AssignmentOut` | `400` invalid doctor/patient, `403` self-created approver, `409` duplicate active pair |
| `PATCH /assignments/{id}` | `AdminAssignmentUpdate` | `AdminAssignmentOut` | `400` past `expires_at`/empty patch, `403` four-eyes, `409` revoked/expired |
| `DELETE /assignments/{id}` | — | `AssignmentOut` | Sets `revoked_at=utcnow()`; audits `REVOKE_ACCESS`; `404` |
| `POST /phi-requests` | `PhiRequestCreate` (`duration_minutes` 15..480) | `201 PhiRequestOut` | `400` unknown `patient_id`; `422` invalid resource type; audits `ACCESS_REQUESTED` |
| `GET /phi-requests` | `?status=&q=&limit=50&offset=0` | `list[PhiRequestOut]` | Lazily expires overdue `ACTIVE` rows |
| `GET /phi-requests/{id}` | — | `PhiRequestOut` | `404`; lazily expires |
| `POST /phi-requests/{id}/revoke` | — | `PhiRequestOut` | `409` if not `PENDING_APPROVAL` or `ACTIVE`; audits `ACCESS_REVOKED` |
| `GET /phi-requests/{id}/scope` | `?resource_type=` | `PhiScopeOut` (`PhiScopeResourceOut` excludes `raw`) | Requester-only, `ACTIVE`, non-expired, excludes `subject_mismatch=true`; audits `PHI_ACCESS`; `403`, `404` |
| `GET /ai-jobs/stats` | — | `AiJobStatsOut` | Reconciles stale jobs (>10m) before counting (`today` in UTC+7) |
| `GET /ai-jobs` | `?q=&status=&window=all\|today\|24h\|7d&limit=50&offset=0` | `list[AiJobOut]` | Reconciles stale jobs first |
| `GET /ai-jobs/{job_id}` | — | `AiJobDetailOut` (`retry_eligibility`, `child_job_ids`) | Reconciles stale jobs first; `404` |
| `POST /ai-jobs/{job_id}/retry` | — | `201 AiJobOut` (child job) | Row-locked eligibility check (`400`/`403`/`409`/`404`); commits `RUNNING` child then executes synchronously |
| `GET /audit-logs` | `?q=&action=&result=&from_ts=&to_ts=&limit=50&offset=0` | `list[AuditLogOut]` | `422` if `from_ts > to_ts`; sanitized `detail` + correlated `duration_ms` |
| `GET /audit-logs/{log_id}` | — | `AuditLogOut` | `404` |
| `GET /telemetry/summary` | `?window=today\|24h\|7d\|all` | `TelemetrySummaryOut` | Aggregated sessions, latency, rapid confirms, block clicks, doc-type durations |
| `GET /ehr/ingest-runs` | `?limit=100` | `list[IngestRunOut]` | Metadata & error positions only (Zero-PHI) |

---

## 4. AI Pipelines & Client-Side PII Masking

### 4.1 Multi-Block Clinical Summary Generation (`src/summary/history/`)
1. **Six-Block Hybrid Architecture:**
   - **Code-Only Blocks (always recomputed fresh):**
     - `overview`: Patient card (name, sex, age computed in UTC+7, visit reason, main problem + active diabetes drug names, QĐ5481 comorbidities).
     - `labs`: Up to 4 most recent encounters across grouped lab/vital keys (`bmi`, `weight`, `bp`, `glucose`, `hba1c`, `urea`, `creatinine`, `egfr`, `uacr`, `cholesterol`, `triglyceride`, `hdl`, `ldl`, `sodium`, `potassium`, `chloride`, `calcium`), flagging `suspect`, `unverified`, and `timing` (`lúc đói` vs `không ghi lúc đói`).
   - **Hybrid Extract + Rule/LLM Blocks:**
     - `deid.py`: Before any text reaches an LLM, patient name variants, patient IDs, identifiers, phone numbers, DOB (`YYYY-MM-DD`, `dd/mm/yyyy`), and street addresses (`line >= 6 chars`) are masked with `[BN]`, `[mã BN]`, `[SĐT]`, `[ngày sinh]`, `[địa chỉ]` while preserving province/city and clinician names.
     - `extract.py` & `medstate.py`: Extracts encounter-level clinical facts and reconciles medication timelines (`medications`: `diabetes`, `cardio`, `other`, `stopped`, `self_bought`, `checked`).
     - `write.py` + `review_conditions.py`: Generates structured `HistoryBlock` (`Bệnh nền`, `Biến chứng`, `Dị ứng`, `Hạ đường huyết`, `Thói quen`, `Gia đình`, `Thủ thuật, nhập viện`) with source ID verification, screening gaps, and level-3 hypoglycemia detection.
     - `last_visit`: Summarizes the latest documented encounter (`items`, `next_visit`, `events`, `missed_visits`).
     - `attention`: Deterministic clinical safety alerts (max 5 items): (1) Level-3 hypoglycemia, (2) Emergency/Inpatient visits since last visit, (3) Prescribed drugs marked `not-taken`/`stopped`/`on-hold` within 12 months, (4) Overdue HbA1c (6m, or 3m if Rx changed) / eGFR & UACR (12m, or 6m if eGFR < 60 or UACR > 30).
2. **Caching & Latency Budgets:**
   - **L1 RAM Cache (`_CACHE`):** `TTL_SECONDS = 300` (`FAILED_TTL_SECONDS = 30`), protected by per-patient `threading.Lock` so 6 parallel frontend section requests share one pipeline run.
   - **L2 Postgres Cache (`summary_llm_cache`):** Keyed by `SHA-256(code_version() + llm_config + sorted(resource_type/id/version_id))`.
   - **Modes:** `SUMMARY_LLM_MODE=cache_only` (default; reads L2 cache, never calls LLM), `off` (code-only fallback), `live` (calls LLM under `wait_budget(SUMMARY_WAIT_SECONDS=20)`).
   - **Block Status & Fallback:** Any failed step marks dependent blocks (`history`, `medications`, `last_visit`, `attention`) as `block_status[block].status = "fallback"` (`extract_failed`, `write_failed`, `last_visit_failed`, `code_error`, `pipeline_error`) and populates `FallbackMaterial`. `POST /summary` refuses to persist partial summaries (`503` `SUMMARY_BLOCK_UNAVAILABLE`).
3. **Human-in-the-Loop (HITL) Review & Validation:**
   - Generated summaries start in `DRAFT` (`ai_job.hitl_status = PENDING_REVIEW`).
   - **Manual/Assistant Edits (`PATCH /summaries/{id}`):**
     - `DoctorEdits` (`version: 1`, `extra="forbid"`, max 30 blocks, max 200 entries/block, total serialized size <= 2 MB).
     - **Locked Labs Rule:** The `labs` block (`title="Chỉ số"`, `column="left"`) cannot be added, deleted, or altered (`422`).
     - **Source Authority Rule:** Every cited `SourceRef` in an edit must already exist in the base summary payload (`422` otherwise); server canonicalizes source objects and strips client-supplied `original`.
     - Saving edits creates a **new `DRAFT` `PatientSummary` row** (preserving history) and requires re-confirmation.
   - **Confirmation & Export:** `POST /summaries/{id}/confirm` atomically sets `status = CONFIRMED` and `AiJob.hitl_status = APPROVED`. Only `CONFIRMED` summaries can be exported to A4 PDF (`/export.pdf`) or IPS FHIR R4 `Bundle(document)` (`/export.fhir`).

### 4.2 Assistant Chat Pipeline (`src/assistant/`)
1. **Deterministic Pre-LLM Gates:** Input prompt-injection & cross-patient ID regex (`check_question`), identity-only query deflection (`identity_only` → explains PII is masked and directs doctor to patient card), and social/greeting shortcut (`social_reply`).
2. **Privacy & Harness (`graph.py`):**
   - `Masker` masks patient PII in conversation history (last 5 user/assistant pairs), user question, and every tool output before wrapping tool results in `<du_lieu_ho_so>...</du_lieu_ho_so>`.
   - Read-only tools bound to the single `patient_id` with per-tool call caps (`max_steps = 6`, `max_input_tokens = 40_000`, `FINISH_STEPS = 2` when building a `CustomBlock`, `tool_choice="none"` escape hatch on limit).
   - **Verification Loop (`check.py`):** Splits sentences, expands grouped tags (`[S2–S5]`), verifies every `[S#]` exists, verifies numbers (`>= 2` digits or decimals), drug terms, and clinical advice (`_ADVICE`) appear in the cited source context. Runs deterministic `autofix()` first; if unresolved and `repairs < 1`, returns `REPAIR_NOTE` to agent; finally `finalize()` hides unverified sentences (`HIDDEN_NOTE`) or outputs raw cited lines.
   - **Polish (`polish.py`):** Optional LLM rewrite verified via `preserved()` (exact `[S#]` tags, dates, numbers, drug terms, H/L flags, negation/status words, length `<= 1.25x + 40`) + second `check_answer()`. Fails closed to draft.
   - **Custom Block (`blocks.py`):** Previews (`chart` / `table`) are HMAC-SHA256 signed with `(jwt_secret, patient_id, user_id, canonical_json)`. Doctors may persist at most 1 `AssistantBlock` per `(patient_id, doctor_id)`.

### 4.3 External Prescription OCR & Client-Side PII Masking

```text
[Browser: File Pick]
   │
   ▼ prepareImage() (image-quality.ts, external-rx.ts)
   ├─ Reject non-image; resize probe short side -> 1000px, ITU-R 601 grayscale
   ├─ Laplacian variance < 40 -> Reject blurry photo ("Ảnh bị mờ...")
   └─ Fit within 2048x2048 canvas (original stays local only)
   │
   ▼ readPage() (deid-reader.ts, deid-image.ts)
   ├─ Local Tesseract.js ("vie", OEM.LSTM_ONLY, /tesseract/, 60s load / 30s read timeout)
   ├─ Upscale short side < 720px -> 1200px (max 3x) for small-text legibility; rotateAuto deskew
   ├─ findIdentity(): detect Vietnamese PII labels (fuzzyFind), >=8-digit numbers, signature zone (8 line-heights)
   ├─ Mask full width above diagnosis / drug list #1, carving holes ONLY for facility, short title, Rx code
   └─ Extract localName, localBirth, deviceCode, identityRegions[]
   │
   ▼ MaskEditor.tsx & maskSendRule()
   ├─ Interactive draw / 8-handle resize / keyboard arrow resize / delete / undo / clear-auto / restore-auto
   ├─ exposedIdentity(): flags any identityRegion with < 60% union mask coverage (red dashed box)
   ├─ maskSendRule():
   │    • maskCount==0 & hasExposed -> "cover-first" (Send BLOCKED)
   │    • maskCount==0 & !hasExposed -> "continuation" (requires "Trang phụ — không in thông tin BN" checkbox)
   │    • maskCount>0 & (hasExposed || !foundBody) -> "review" (requires "Tôi đã kiểm tra ảnh và xác nhận gửi")
   │    • otherwise -> "ready" (Send enabled)
   └─ maskedJpeg(): burns solid #000 rectangles onto canvas -> JPEG q=0.9 base64 (<= 3MB)
   │
   ▼ POST /patients/{id}/external-rx/scan (src/api/external_rx.py)
   ├─ Check OCR_RX_ENABLED, JPEG SOF <= 3MB, OPENAI_API_KEY, 24h scans_last_24h < OCR_RX_DAILY_LIMIT (200)
   ├─ OpenAI Vision Chat Completions (json_schema strict=true, no LangSmith)
   ├─ Reject HANDWRITTEN / EMPTY (422); detect leaked PII on masked image (leak=true)
   ├─ Match patient (device non-accented + birth year OR image check), fix facility_accents, check duplicate code
   └─ Doctor reviews line-by-line (up to 3 pages), clears "[?]", checks verified lines -> POST /external-rx
```

### 4.4 Error Taxonomy, 3-Step Failure Diagnosis, Retry Guards & Stale Reconciliation
- **Standardized `error_code` Taxonomy:**
  - *Summary / AI Jobs:* `SUMMARY_BLOCK_UNAVAILABLE`, `SUMMARY_PIPELINE_ERROR`, `AI_JOB_TIMEOUT`, `FHIR_FETCH`, `VALIDATION_FAILED` (plus `block_status` reasons: `extract_failed`, `write_failed`, `last_visit_failed`, `code_error`, `pipeline_error`).
  - *Assistant:* `ASSISTANT_TIMEOUT`, `ASSISTANT_UPSTREAM_ERROR`, `ASSISTANT_FALLBACK`, `ASSISTANT_LLM_ERROR`.
  - *External Rx OCR:* `OCR_DISABLED`, `INVALID_IMAGE`, `IMAGE_TOO_LARGE`, `NON_JPEG`, `INVALID_SCAN_REQUEST`, `OCR_MISSING_API_KEY`, `DAILY_LIMIT`, `HANDWRITTEN`, `EMPTY`, `OPENAI_AUTH`, `OPENAI_MODEL`, `OPENAI_PERMISSION`, `OPENAI_QUOTA`, `OPENAI_UPSTREAM`, `OPENAI_TIMEOUT`, `OPENAI_CONNECTION`, `OPENAI_OUTPUT`, `OCR_INTERNAL`.
- **3-Step Deterministic Failure Diagnosis (`explainAiJobFailure` in `admin-source.ts`):**
  1. *Nguyên nhân dừng tác vụ:* Regex-maps `errorCode` + `sanitizedError` against `AI_FAILURE_REASONS` (`extract_failed`, `summary_pipeline_error`, `code_error`, `write_failed`, `last_visit_failed`, `summary_block_unavailable`, `EHR_CONTEXT_FETCH`); classifies `dataIssue = true` for `EHR_CONTEXT_FETCH` or `extract_failed | code_error | ehr_*`.
  2. *Lịch sử chạy lại:* Counts linked retry attempts and failed retries; warns if `dataIssue` persists across retries (`"Lượt chạy lại vẫn gặp lỗi dữ liệu..."`).
  3. *Hướng xử lý khuyến nghị:* Instructs admin to verify/repair upstream EHR data before retrying when `dataIssue=true`, or escalate `job_code` + `error_code` to engineering otherwise.
- **Synchronous Retry Guards (`_evaluate_retry` + `retry_ai_job`):**
  1. `job_type == "SUMMARY_GENERATION"` (`400` otherwise).
  2. `status == "FAILED"` (`409` otherwise).
  3. No newer `RUNNING` or `COMPLETED` `SUMMARY_GENERATION` job exists for the same `patient_id` (`409`).
  4. No child job with `parent_job_id == job.id` already exists (`409`).
  5. `retryable == True` (`400`).
  6. `origin_auth_valid == True`, `requested_by` user exists & `is_active`, and still holds an active `DoctorPatient` assignment for `patient_id` (`403`).
  - Execution acquires row/table lock, creates child `AiJob(status="RUNNING", parent_job_id=job.id)`, commits to release lock, then runs `execute_summary_job()` synchronously.
- **10-Minute Stale Job Reconciliation (`_reconcile_stale_ai_jobs`):**
  - Invoked automatically on `GET /admin/ai-jobs/stats`, `GET /admin/ai-jobs`, and `GET /admin/ai-jobs/{job_id}`.
  - Any job in `PENDING` or `RUNNING` whose `started_at ?? created_at` is older than `10 minutes` is transitioned to `FAILED` with `error_code = "AI_JOB_TIMEOUT"`, `error_summary = "Tác vụ bị gián đoạn hoặc quá thời gian chờ xử lý."`, `finished_at = now_utc`, and `retryable = (job_type == "SUMMARY_GENERATION")`.

---

## 5. Frontend Pages, Shared Components & UX Rules

### 5.1 Complete Route Map
- **Public / Auth:** `/` (token/role redirector), `/login` (split showcase + interactive login form).
- **Doctor Portal (`AuthGuard requiredRole="DOCTOR"` + `DoctorShell`):**
  - `/patients`: Assigned patient list with live search (accent-folded) & summary status filter pills (`Tất cả`, `Chưa xem`, `Chưa có tóm tắt`, `Đã xác nhận`).
  - `/patients/[id]`: 6-block summary workspace, HITL confirm/edit/PDF export, `CustomBlockCard`, `ExternalRxPanel`, `AssistantChat` (SSE), `SourceDrawer`.
  - `/patients/[id]/records`: Full PDF document browser (6 group filters, accent-folded & abbreviation-expanded search snippets, persistent PDF pane).
  - `/patients/[id]/since-summary`: Fallback Page 1 (prior summary + new documents after cutoff).
  - `/patients/phi-approvals`: Doctor queue to approve/reject `PENDING_APPROVAL` PHI requests or revoke `ACTIVE` requests (`can_approve` scoped).
- **Admin Portal (`AuthGuard requiredRole="ADMIN"` + `AdminShell`):**
  - `/admin`: Governance & observability dashboard (KPI cards, AI reliability & failure-cause breakdown, queue health, `AdminTelemetryPanel`, recent audit table, EHR ingest status).
  - `/admin/users`, `/admin/users/new`, `/admin/users/[id]`: User directory, account creation, active/lock toggle, doctor-patient assignment grant/update/revoke.
  - `/admin/phi-requests`, `/admin/phi-requests/new`, `/admin/phi-requests/[id]`: Emergency PHI request creation, listing, detail, revocation.
  - `/admin/phi-requests/[id]/scope`: Read-only metadata-only PHI scope viewer guarded by `watchPhiScope()` (10s visible polling + client-side expiry timer + tab-hide revalidation).
  - `/admin/ai-jobs`, `/admin/ai-jobs/[id]`: AI job monitor, 3-step failure diagnosis, retry eligibility checklist, synchronous retry trigger.
  - `/admin/audit-logs`, `/admin/audit-logs/[id]`: Filterable immutable audit log viewer with correlated dwell durations and anomaly flag badges.

### 5.2 Clean Post-Login Shell & Unified Account Footer
- **Brand Lockup (`BrandLockup.tsx`):**
  - Post-login sidebars (`DoctorShell` and `AdminShell`) render `<BrandLockup variant="sidebar" />` inside `.portal-sidebar-heading`: a **flat horizontal SotaMed lockup** (`LogoMark` + `SOTAMED` wordmark, zero floating pill wrapper, zero drop-shadow, zero redundant portal subtitle).
  - The login showcase uses `variant="pill"` on the hero panel.
  - When the desktop Doctor sidebar is collapsed (`72px`), the lockup switches to the compact `LogoMark` (`32px`).
- **Unified 2-Row Account Footer (`PortalAccountFooter.tsx`):**
  - Shared identically at the bottom of both `DoctorShell` and `AdminShell` sidebars (`.portal-account-footer`):
    - **Row 1 (`.portal-account-row`):** Left side displays `full_name` (fallback `username`) on line 1 and non-duplicated role label (`Bác sĩ` / `Quản trị viên`, falling back to `username` if role equals display name) on line 2; right side renders the `44×44px` Light/Dark `ThemeToggle`.
    - **Row 2 (`.portal-logout`):** Full-width red-accented (`--critical-fg` / `--critical-border` / `--critical-bg` hover) `Đăng xuất` button (`min-height: 44px`). Collapses cleanly to a centered `44×44px` icon button in collapsed Doctor mode.

### 5.3 Zero-PHI, Formatting, Accessibility & Responsive Rules
- **Zero-PHI Governance Rules:**
  - Admin endpoints and views never expose patient names, DOBs, phone numbers, addresses, raw FHIR JSON (`PhiScopeResourceOut` excludes `raw`), LLM prompts, or free-text audit notes. Only `SYN-xxx` patient IDs, allowlisted audit key-value pairs, and sanitized error codes appear.
  - Frontend `api.ts` never logs request/response payloads; auth tokens are stored strictly in `sessionStorage` (`access_token`).
- **Vietnamese `UTC+7` Formatting (`format.ts`):**
  - Date-only strings (`YYYY-MM-DD`, e.g., `birth_date`) format in UTC (`calendarDateFormatter`) so calendar dates never shift across timezones.
  - Timestamps without offsets are normalized as UTC (`utcTimestamp`), then displayed in `Asia/Ho_Chi_Minh` (`dd/mm/yyyy`, `HH:mm dd/mm/yyyy`, or `dd/mm/yyyy HH:mm:ss (UTC+7)`).
  - Numbers use Vietnamese decimal commas (`8,1`); durations format as `< 0,1 giây` or `X,Y giây`.
- **WCAG AA Light/Dark Tokens (`tokens.css`):**
  - Every color uses CSS `light-dark(lightHex, darkHex)` paired with `color-scheme: light dark` and `data-theme="light"|"dark"` override (`sessionStorage` key `sotamed-theme`):
    - `--bg-canvas`: `#F3F7FC` / `#0B1220`, `--bg-surface`: `#FFFFFF` / `#111A2B`, `--bg-subtle`: `#F1F7FF` / `#172236`, `--bg-hover`: `#E6F0FF` / `#1D2A41`.
    - `--text-primary`: `#091E42` / `#E6EDF7`, `--text-secondary`: `#44546F` / `#A7B4C8`, `--text-muted`: `#626F86` / `#8492A8`.
    - `--brand-primary`: `#1667C0` / `#5AA2FF`, `--brand-strong`: `#004AAD` / `#8CC0FF`, `--critical-fg`: `#B42318` / `#F97066`, `--warning-fg`: `#B54708` / `#FDB022`, `--success-fg`: `#067647` / `#47CD89`.
- **Responsive Layout & Touch Targets:**
  - **Desktop (`1440px`):** Fixed `256px` left sidebar (`72px` when Doctor sidebar is collapsed); summary view uses a 2-column grid (`1.5fr / 1fr`) switching to 1 column at `<= 900px`.
  - **Mobile (`400px` / `<= 899px`):** Sidebar converts to an off-canvas `inert` slide-over drawer with backdrop, focus trap, and Escape dismissal; patient list converts from `<table>` to stacked cards (`<= 720px`); OCR dialog goes full-viewport stacked (`<= 760px`).
  - **Minimum Touch Targets:** All interactive controls (`.theme-toggle`, `.doctor-icon-button`, `.doctor-nav-link`, `.admin-nav-link`, `.portal-logout`, `.secondary-button`, `.primary-button`, `.erx-control`, `.erx-close`, `.erx-check`, `.records-search-box`, `.admin-menu-button`) enforce `min-height >= 44px` (`min-width >= 44px` for icon buttons).

---

## 6. Seed Data & Test Matrix

### 6.1 Synthetic Seed Dataset (`src/seed.py`, `src/auth/seed.py`, `data/ho_so/`)
**Demo Accounts (dev password `Demo@123`, override via `SEED_PASSWORD`):**
- `admin` — `Quản trị viên` (`ADMIN`)
- `bs.hang` — `BS. Hằng` (`DOCTOR`, `practitioner_id="pr-hang"`, assigned `*` all patients, `can_approve=True`)
- `bs.trang` — `BS. Trang` (`DOCTOR`, `practitioner_id="pr-trang"`, assigned `SYN-004..SYN-008`, `can_approve=True`)
- `bs.duc` — `BS. Đức` (`DOCTOR`, `practitioner_id="pr-duc"`, assigned `SYN-009..SYN-010`, `can_approve=False`)

**Synthetic Patient Bundles (`SYN-001`..`SYN-010`):**

| ID | Full Name | Gender | Birth Date | Province | Phone | Synthetic BHYT ID |
|---|---|---|---|---|---|---|
| `SYN-001` | Trần Văn Hùng | `male` | `1966-05-14` | Nam Định | `0900 112 301` | `GD4360112300011` |
| `SYN-002` | Nguyễn Thị Thu Hương | `female` | `1974-03-22` | Hà Nội | `0900 112 302` | `GD4010112300022` |
| `SYN-003` | Lê Văn Bình | `male` | `1959-08-02` | Thái Bình | `0900 112 303` | `HT3340112300033` |
| `SYN-004` | Phạm Thị Ngọc Ánh | `female` | `1981-01-19` | Hải Phòng | `0900 112 304` | `DN4310112300044` |
| `SYN-005` | Đỗ Thị Mai | `female` | `1968-06-30` | Bắc Ninh | `0900 112 305` | `HT2270112300055` |
| `SYN-006` | Vũ Đức Thắng | `male` | `1977-11-05` | Hưng Yên | `0900 112 306` | `DN4330112300066` |
| `SYN-007` | Hoàng Minh Quân | `male` | `1971-02-11` | Hà Nội | `0900 112 307` | `GD4010112300077` |
| `SYN-008` | Bùi Thị Lan | `female` | `1963-09-09` | Ninh Bình | `0900 112 308` | `HT2370112300088` |
| `SYN-009` | Ngô Văn Thành | `male` | `1956-04-27` | Hà Nam | `0900 112 309` | `HT2350112300099` |
| `SYN-010` | Lý Thị Hồng | `female` | `1969-12-03` | Vĩnh Phúc | `0900 112 310` | `GD4260112300110` |

**Seeded `AiJob` Examples:** 6 `SUMMARY_GENERATION` rows (`COMPLETED` + `APPROVED`, `RUNNING`, `PENDING`, `FAILED` + `AI_JOB_TIMEOUT` retryable, `FAILED` + `FHIR_FETCH` retryable, `FAILED` + `VALIDATION_FAILED` non-retryable).

### 6.2 Prioritized Test Matrix

#### Backend (`pytest`)
| Priority | Suite / Target | Core Verification Scenarios |
|---|---|---|
| **P0** | Auth & RBAC (`test_auth`, `test_rbac`, `test_security_fixes`) | Production rejects weak/default `JWT_SECRET`; login constant-time check; logout & user deactivation immediately invalidate JWT via `token_version`; unassigned patient returns `404`; non-ADMIN receives `403` on `/admin/*`; non-DOCTOR receives `403` on `/patients/*`. |
| **P0** | Admin Governance & Four-Eyes (`test_admin`, `test_admin_read`) | Duplicate active assignment returns `409`; admin cannot grant `can_approve=true` to self-created doctor (`403`); atomic conditional `PATCH /assignments/{id}` returns `409` on expired/revoked assignment; `patient-options` returns zero PHI. |
| **P0** | PHI Requests & Scope (`test_phi_requests`) | `PENDING_APPROVAL -> ACTIVE` computes `expires_at`; lazy `EXPIRED` transition on read/revoke; `GET /scope` excludes `raw` FHIR JSON, enforces requester identity, rejects `subject_mismatch`, and blocks expired/revoked requests (`403`). |
| **P0** | Audit & Telemetry (`test_telemetry_and_audit_br`) | PostgreSQL trigger blocks `UPDATE`/`DELETE` on `audit_log`; read deduplication (`30s`/`120s`) respects `(user, action, patient, detail)`; burst detection flags `ANOMALY_BURST` at `>10` patients or `>20` accesses/60s; detail sanitizer strips free text; telemetry enforces `30/60s` rate limit (`429`) & `RAPID_CONFIRM` (<5s). |
| **P1** | Summary Lifecycle & AI Jobs (`test_summary_lifecycle_and_ai_jobs`, `test_ai_jobs`, `test_summary_edits`, `test_summary_export`) | Stale `PENDING`/`RUNNING` jobs (>10m) reconcile to `FAILED/AI_JOB_TIMEOUT`; concurrent retry creates exactly 1 child job & releases lock during build; `PATCH /summaries/{id}` locks `labs` & source authority and creates new `DRAFT`; PDF/FHIR export rejects `DRAFT` (`409`) and succeeds on `CONFIRMED`. |
| **P1** | EHR Ingest & Summary Rules (`test_ingest`, `test_documents`, `test_summary`, `test_attention`) | Rejects invalid Bundles without PHI in errors; duplicate SHA-256 -> `SKIPPED`; version mutation rejected; `subject_mismatch` flagged; `text/plain` & `windows-1258` & HTML decode cleanly; `attention` & `labs` rules (suspect/swapped BP, overdue HbA1c/eGFR/UACR). |
| **P1** | Assistant & External Rx (`test_guard`, `test_privacy`, `test_tools`, `test_external_rx`) | Input/output prompt injection & cross-patient blocking; `Masker` redacts all patient PII; `check_answer` / `polish.preserved` catch fabricated numbers/tags/advice; `CustomBlock` HMAC verification; OCR JPEG SOF check, daily cap (`429`), `[?]` & future date & duplicate blocks (`409`/`422`). |

#### Frontend (`node --test` & Playwright Smoke)
| Priority | Suite / Target | Core Verification Scenarios |
|---|---|---|
| **P0** | PII Masking & Image Quality (`deid-image.test.mjs`, `image-quality.test.mjs`, `external-rx-rules.test.mjs`) | `findIdentity` masks top identity bands, `LONG_NUMBER >= 8`, signature zones while sparing facility/code; `exposedIdentity` detects `< 60%` coverage; `maskSendRule` blocks uncovered PII; `laplacianVariance < 40` rejects blurry images; `blockers` enforces `[?]`, future date, patient & duplicate confirmations. |
| **P0** | Auth, Access & PHI Scope (`patient-access.test.mjs`, `admin-patient-options-and-scope.test.mjs`) | Clears stale cached PHI on `401`/`403`/`404`; `watchPhiScope` stops polling & switches to `denied` on client expiry, `403`, or `401`. |
| **P1** | Formatting, Dwell & Telemetry (`format.test.mjs`, `active-dwell.test.mjs`, `source-document-telemetry.test.mjs`) | UTC+7 conversions keep `DATE_ONLY` unshifted; `createActiveDwellEngine` pauses on hidden tab/180s idle, caps at 15 min, discards <1.5s bounces without interaction. |
| **P1** | Browser Shell & Navigation Smoke (`workspace-navigation.smoke.mjs`, `patient-navigation.smoke.mjs`, `records.smoke.mjs`) | Flat horizontal `BrandLockup` (no shadow/border in sidebars) & 2-row `PortalAccountFooter` (display name + non-duplicated role + ThemeToggle + red Logout) across Doctor & Admin in Light/Dark at `1440px` & `400px` with zero horizontal overflow; persistent sidebar & zero auth re-fetch across patient tabs; PDF iframe survives search/filter/out-of-order responses. |

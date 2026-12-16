"""Database schema bootstrap and idempotent seed runner for SotaMed Portal."""

from __future__ import annotations

import hashlib
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

# Import all ORM models so Base.metadata.create_all registers all 16 tables.
import src.assistant.blocks  # noqa: F401
import src.assistant.conversation  # noqa: F401
import src.auth.models  # noqa: F401
import src.ehr.models  # noqa: F401
import src.ocr.store  # noqa: F401
import src.summary.cache  # noqa: F401
from src.auth.models import AiJob, AiJobStatus, AiJobType, HitlStatus, User
from src.auth.seed import seed_assignments, seed_roles_and_users
from src.db import Base, get_engine, get_session_factory, utcnow
from src.ehr.models import FhirResource, IngestRun, IngestStatus, Patient

SYNTHETIC_PATIENTS: tuple[dict[str, str], ...] = (
    {
        "id": "SYN-001",
        "full_name": "Trần Văn Hùng",
        "gender": "male",
        "birth_date": "1966-05-14",
        "province": "Nam Định",
        "phone": "0900 112 301",
        "bhyt": "GD4360112300011",
        "condition_code": "E11.9",
        "condition_text": "Đái tháo đường type 2 không có biến chứng",
    },
    {
        "id": "SYN-002",
        "full_name": "Nguyễn Thị Thu Hương",
        "gender": "female",
        "birth_date": "1974-03-22",
        "province": "Hà Nội",
        "phone": "0900 112 302",
        "bhyt": "GD4010112300022",
        "condition_code": "I10",
        "condition_text": "Tăng huyết áp vô căn",
    },
    {
        "id": "SYN-003",
        "full_name": "Lê Văn Bình",
        "gender": "male",
        "birth_date": "1959-08-02",
        "province": "Thái Bình",
        "phone": "0900 112 303",
        "bhyt": "HT3340112300033",
        "condition_code": "E11.2",
        "condition_text": "Đái tháo đường type 2 có biến chứng thận",
    },
    {
        "id": "SYN-004",
        "full_name": "Phạm Thị Ngọc Ánh",
        "gender": "female",
        "birth_date": "1981-01-19",
        "province": "Hải Phòng",
        "phone": "0900 112 304",
        "bhyt": "DN4310112300044",
        "condition_code": "E78.5",
        "condition_text": "Rối loạn lipid máu",
    },
    {
        "id": "SYN-005",
        "full_name": "Đỗ Thị Mai",
        "gender": "female",
        "birth_date": "1968-06-30",
        "province": "Bắc Ninh",
        "phone": "0900 112 305",
        "bhyt": "HT2270112300055",
        "condition_code": "E11.9",
        "condition_text": "Đái tháo đường type 2",
    },
    {
        "id": "SYN-006",
        "full_name": "Vũ Đức Thắng",
        "gender": "male",
        "birth_date": "1977-11-05",
        "province": "Hưng Yên",
        "phone": "0900 112 306",
        "bhyt": "DN4330112300066",
        "condition_code": "I10",
        "condition_text": "Tăng huyết áp độ 2",
    },
    {
        "id": "SYN-007",
        "full_name": "Hoàng Minh Quân",
        "gender": "male",
        "birth_date": "1971-02-11",
        "province": "Hà Nội",
        "phone": "0900 112 307",
        "bhyt": "GD4010112300077",
        "condition_code": "E11.9",
        "condition_text": "Đái tháo đường type 2 ổn định",
    },
    {
        "id": "SYN-008",
        "full_name": "Bùi Thị Lan",
        "gender": "female",
        "birth_date": "1963-09-09",
        "province": "Ninh Bình",
        "phone": "0900 112 308",
        "bhyt": "HT2370112300088",
        "condition_code": "E11.65",
        "condition_text": "Đái tháo đường type 2 tăng đường huyết",
    },
    {
        "id": "SYN-009",
        "full_name": "Ngô Văn Thành",
        "gender": "male",
        "birth_date": "1956-04-27",
        "province": "Hà Nam",
        "phone": "0900 112 309",
        "bhyt": "HT2350112300099",
        "condition_code": "I25.9",
        "condition_text": "Bệnh tim thiếu máu cục bộ mạn tính",
    },
    {
        "id": "SYN-010",
        "full_name": "Lý Thị Hồng",
        "gender": "female",
        "birth_date": "1969-12-03",
        "province": "Vĩnh Phúc",
        "phone": "0900 112 310",
        "bhyt": "GD4260112300110",
        "condition_code": "E11.9",
        "condition_text": "Đái tháo đường type 2 kèm tăng huyết áp",
    },
)


def seed_patients_and_fhir(db: Session) -> int:
    """Idempotently seed synthetic patients SYN-001..SYN-010 and baseline FHIR resources."""
    now = utcnow()
    created_patients = 0

    for spec in SYNTHETIC_PATIENTS:
        pid = spec["id"]
        source_file = f"seed/{pid}.json"
        sha = hashlib.sha256(f"sotamed-seed-{pid}".encode()).hexdigest()

        ingest_run = db.scalar(select(IngestRun).where(IngestRun.sha256 == sha))
        if ingest_run is None:
            ingest_run = IngestRun(
                started_at=now,
                source_file=source_file,
                sha256=sha,
                patient_id=pid,
                status=IngestStatus.ACCEPTED.value,
                resource_count=3,
                new_versions=3,
                errors=[],
            )
            db.add(ingest_run)
            db.flush()

        patient = db.get(Patient, pid)
        if patient is None:
            patient = Patient(
                id=pid,
                full_name=spec["full_name"],
                gender=spec["gender"],
                birth_date=date.fromisoformat(spec["birth_date"]),
                last_ingest_run_id=ingest_run.id,
            )
            db.add(patient)
            db.flush()
            created_patients += 1

        # Baseline Patient, Encounter, and Condition FHIR resources (append-only)
        patient_raw = {
            "resourceType": "Patient",
            "id": pid,
            "name": [{"text": spec["full_name"]}],
            "gender": spec["gender"],
            "birthDate": spec["birth_date"],
            "telecom": [{"system": "phone", "value": spec["phone"]}],
            "address": [{"state": spec["province"]}],
            "identifier": [{"system": "https://bhyt.vn/id", "value": spec["bhyt"]}],
        }
        enc_id = f"enc-{pid.lower()}-1"
        enc_raw = {
            "resourceType": "Encounter",
            "id": enc_id,
            "status": "finished",
            "subject": {"reference": f"Patient/{pid}"},
            "period": {"start": (now - timedelta(days=7)).isoformat()},
        }
        cond_id = f"cond-{pid.lower()}-1"
        cond_raw = {
            "resourceType": "Condition",
            "id": cond_id,
            "subject": {"reference": f"Patient/{pid}"},
            "encounter": {"reference": f"Encounter/{enc_id}"},
            "code": {
                "coding": [
                    {"system": "http://hl7.org/fhir/sid/icd-10", "code": spec["condition_code"]}
                ],
                "text": spec["condition_text"],
            },
        }

        resources = [
            ("Patient", pid, 1, None, None, None, None, None, f"Patient/{pid}", patient_raw),
            (
                "Encounter",
                enc_id,
                1,
                enc_id,
                "finished",
                None,
                None,
                None,
                f"Patient/{pid}",
                enc_raw,
            ),
            (
                "Condition",
                cond_id,
                1,
                enc_id,
                "active",
                "http://hl7.org/fhir/sid/icd-10",
                spec["condition_code"],
                spec["condition_text"],
                f"Patient/{pid}",
                cond_raw,
            ),
        ]

        for rtype, rid, vid, e_id, rstatus, csys, code, ctext, sref, raw in resources:
            exists = db.get(FhirResource, (pid, rtype, rid, vid))
            if exists is None:
                db.add(
                    FhirResource(
                        patient_id=pid,
                        resource_type=rtype,
                        resource_id=rid,
                        version_id=vid,
                        encounter_id=e_id,
                        effective_at=now - timedelta(days=7),
                        status=rstatus,
                        code_system=csys,
                        code=code,
                        code_text=ctext,
                        last_updated=now,
                        full_url=f"urn:uuid:{pid}-{rtype}-{rid}",
                        subject_ref=sref,
                        subject_mismatch=False,
                        raw=raw,
                        ingest_run_id=ingest_run.id,
                        ingested_at=now,
                    )
                )

    db.flush()
    return created_patients


def seed_ai_jobs(db: Session, users_by_name: dict[str, User]) -> None:
    """Idempotently seed 6 sample SUMMARY_GENERATION AiJob rows per docs/ARCHITECTURE.md."""
    existing_count = db.query(AiJob).count()
    if existing_count > 0:
        return

    bs_hang = users_by_name["bs.hang"]
    bs_trang = users_by_name["bs.trang"]
    now = utcnow()

    sample_jobs = [
        AiJob(
            job_type=AiJobType.SUMMARY_GENERATION.value,
            patient_id="SYN-001",
            requested_by=bs_hang.id,
            status=AiJobStatus.COMPLETED.value,
            hitl_status=HitlStatus.APPROVED.value,
            retryable=False,
            origin_auth_valid=True,
            duration_ms=1850,
            started_at=now - timedelta(hours=3),
            finished_at=now - timedelta(hours=3) + timedelta(milliseconds=1850),
            created_at=now - timedelta(hours=3),
        ),
        AiJob(
            job_type=AiJobType.SUMMARY_GENERATION.value,
            patient_id="SYN-002",
            requested_by=bs_hang.id,
            status=AiJobStatus.RUNNING.value,
            hitl_status=HitlStatus.NOT_APPLICABLE.value,
            retryable=False,
            origin_auth_valid=True,
            started_at=now - timedelta(minutes=1),
            created_at=now - timedelta(minutes=1),
        ),
        AiJob(
            job_type=AiJobType.SUMMARY_GENERATION.value,
            patient_id="SYN-003",
            requested_by=bs_hang.id,
            status=AiJobStatus.PENDING.value,
            hitl_status=HitlStatus.NOT_APPLICABLE.value,
            retryable=False,
            origin_auth_valid=True,
            created_at=now - timedelta(seconds=30),
        ),
        AiJob(
            job_type=AiJobType.SUMMARY_GENERATION.value,
            patient_id="SYN-004",
            requested_by=bs_trang.id,
            status=AiJobStatus.FAILED.value,
            error_code="AI_JOB_TIMEOUT",
            error_summary="Tác vụ bị gián đoạn hoặc quá thời gian chờ xử lý.",
            retryable=True,
            origin_auth_valid=True,
            hitl_status=HitlStatus.NOT_APPLICABLE.value,
            started_at=now - timedelta(minutes=25),
            finished_at=now - timedelta(minutes=15),
            created_at=now - timedelta(minutes=25),
        ),
        AiJob(
            job_type=AiJobType.SUMMARY_GENERATION.value,
            patient_id="SYN-005",
            requested_by=bs_trang.id,
            status=AiJobStatus.FAILED.value,
            error_code="FHIR_FETCH",
            error_summary="Không thể truy xuất dữ liệu FHIR từ kho lưu trữ.",
            retryable=True,
            origin_auth_valid=True,
            hitl_status=HitlStatus.NOT_APPLICABLE.value,
            started_at=now - timedelta(hours=2),
            finished_at=now - timedelta(hours=2) + timedelta(seconds=2),
            created_at=now - timedelta(hours=2),
        ),
        AiJob(
            job_type=AiJobType.SUMMARY_GENERATION.value,
            patient_id="SYN-006",
            requested_by=bs_trang.id,
            status=AiJobStatus.FAILED.value,
            error_code="VALIDATION_FAILED",
            error_summary="Dữ liệu đầu ra không đạt kiểm tra hợp lệ.",
            retryable=False,
            origin_auth_valid=True,
            hitl_status=HitlStatus.NOT_APPLICABLE.value,
            started_at=now - timedelta(hours=1),
            finished_at=now - timedelta(hours=1) + timedelta(seconds=4),
            created_at=now - timedelta(hours=1),
        ),
    ]
    db.add_all(sample_jobs)
    db.flush()


def init_schema() -> None:
    """Create all database tables if they do not exist."""
    engine = get_engine()
    Base.metadata.create_all(bind=engine)


def seed_all(db: Session | None = None) -> dict[str, int]:
    """Bootstrap schema and idempotently populate all demo/synthetic seed data."""
    init_schema()
    own_session = db is None
    session = get_session_factory()() if own_session else db
    assert session is not None
    try:
        users_by_name = seed_roles_and_users(session)
        created_patients = seed_patients_and_fhir(session)
        seed_assignments(session, users_by_name)
        seed_ai_jobs(session, users_by_name)
        session.commit()
        return {
            "users": len(users_by_name),
            "patients_created": created_patients,
        }
    except Exception:
        session.rollback()
        raise
    finally:
        if own_session:
            session.close()


if __name__ == "__main__":
    result = seed_all()
    print(f"SotaMed Portal seed completed: {result}")

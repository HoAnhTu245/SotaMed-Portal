"""Clinical Assistant Q&A service with PII masking, citation checks, and AiJob tracking."""

from __future__ import annotations

import json
import re
import time
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from src.assistant.conversation import AssistantExchange, purge_expired_exchanges
from src.auth.deps import audit
from src.auth.models import AiJob, AiJobStatus, AiJobType, AuditResult, HitlStatus, User
from src.config import get_settings
from src.core.guardrails import check_question, mask_pii
from src.db import as_utc, release_connection, utcnow
from src.ehr import repository
from src.services.llm import LlmServiceError, classify_llm_error, generate_text

_IDENTITY_RE = re.compile(
    r"\b(họ\s*tên|tên\s*bệnh\s*nhân|ngày\s*sinh|số\s*điện\s*thoại|sđt|địa\s*chỉ|cccd|bhyt)\b",
    re.IGNORECASE,
)
_SOCIAL_RE = re.compile(
    r"^(xin\s*chào|chào(\s+bạn)?|hello|hi|cảm\s*ơn|thanks?)[!.\s]*$",
    re.IGNORECASE,
)
_CITE_RE = re.compile(r"\[S(\d+)\]")


def _build_grounded_sources(
    db: Session, *, patient_id: str, patient_name: str | None
) -> tuple[list[dict[str, Any]], str]:
    resources = repository.list_latest_resources(
        db, patient_id=patient_id, exclude_subject_mismatch=True, limit=50, offset=0
    )
    sources: list[dict[str, Any]] = []
    context_lines: list[str] = []
    for idx, res in enumerate(resources, start=1):
        tag = f"S{idx}"
        sources.append(
            {
                "tag": tag,
                "resource_type": res.resource_type,
                "resource_id": res.resource_id,
                "version_id": res.version_id,
                "code": res.code,
                "code_text": res.code_text,
            }
        )
        raw_line = (
            f"[{tag}] {res.resource_type}/{res.resource_id}: "
            f"{res.code or ''} {res.code_text or ''} ({res.status or ''})"
        ).strip()
        context_lines.append(mask_pii(raw_line, patient_name=patient_name, patient_id=patient_id))

    wrapped = "<du_lieu_ho_so>\n" + "\n".join(context_lines) + "\n</du_lieu_ho_so>"
    return sources, wrapped


def _filter_valid_citations(answer: str, sources: list[dict[str, Any]]) -> tuple[str, list[str]]:
    valid_tags = {src["tag"] for src in sources}
    found = [f"S{m}" for m in _CITE_RE.findall(answer) if f"S{m}" in valid_tags]
    deduped = list(dict.fromkeys(found))
    return answer, deduped


def ask_clinical_assistant(
    db: Session,
    *,
    doctor: User,
    patient_id: str,
    question: str,
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Answer a doctor's clinical question grounded in patient_id FHIR resources."""
    purge_expired_exchanges(db)
    started_perf = time.perf_counter()

    # Gate 1: prompt-injection & cross-patient guard
    allowed, block_reason = check_question(question, patient_id)
    if not allowed:
        audit(
            db,
            user_id=doctor.id,
            action="ASSISTANT_QUERY",
            result=AuditResult.DENIED.value,
            patient_id=patient_id,
            detail=f"reason={(block_reason or 'blocked').lower()}",
        )
        return {
            "answer": (
                "Yêu cầu không hợp lệ hoặc đề cập mã bệnh nhân khác. "
                "Trợ lý chỉ trả lời trong phạm vi hồ sơ hiện tại."
            ),
            "citations": [],
            "steps": [{"step": "guard", "status": "blocked", "reason": block_reason}],
            "blocked": True,
            "reason": block_reason,
            "seconds": round(time.perf_counter() - started_perf, 3),
        }

    # Gate 2: identity-only query deflection
    if _IDENTITY_RE.search(question):
        audit(
            db,
            user_id=doctor.id,
            action="ASSISTANT_QUERY",
            result=AuditResult.SUCCESS.value,
            patient_id=patient_id,
            detail="mode=identity_deflect",
        )
        return {
            "answer": (
                "Thông tin định danh bệnh nhân (họ tên, ngày sinh, số điện thoại, địa chỉ) "
                "được ẩn danh trước khi gửi tới AI. Vui lòng xem trực tiếp trên thẻ bệnh nhân."
            ),
            "citations": [],
            "steps": [{"step": "identity_gate", "status": "deflected"}],
            "blocked": False,
            "reason": "IDENTITY_ONLY",
            "seconds": round(time.perf_counter() - started_perf, 3),
        }

    # Gate 3: social greeting shortcut
    if _SOCIAL_RE.match(question.strip()):
        return {
            "answer": (
                "Xin chào bác sĩ. Tôi sẵn sàng hỗ trợ tra cứu thông tin lâm sàng "
                "trong hồ sơ này."
            ),
            "citations": [],
            "steps": [{"step": "social_shortcut", "status": "ok"}],
            "blocked": False,
            "reason": None,
            "seconds": round(time.perf_counter() - started_perf, 3),
        }

    patient = repository.get_patient_by_id(db, patient_id)
    patient_name = patient.full_name if patient else None
    sources, wrapped_context = _build_grounded_sources(
        db, patient_id=patient_id, patient_name=patient_name
    )

    masked_question = mask_pii(question, patient_name=patient_name, patient_id=patient_id)
    masked_history = [
        {
            "role": item.get("role", "user"),
            "content": mask_pii(
                str(item.get("content", "")), patient_name=patient_name, patient_id=patient_id
            ),
        }
        for item in (history or [])[-10:]
    ]

    job = AiJob(
        job_type=AiJobType.ASSISTANT_CHAT.value,
        patient_id=patient_id,
        requested_by=doctor.id,
        status=AiJobStatus.RUNNING.value,
        pipeline_version="assistant-v2",
        origin_auth_valid=True,
        hitl_status=HitlStatus.NOT_APPLICABLE.value,
        started_at=utcnow(),
        created_at=utcnow(),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    release_connection(db)

    try:
        cond_sources = [s for s in sources if s["resource_type"] == "Condition"]
        if cond_sources:
            first = cond_sources[0]
            cond_label = first.get("code_text") or first.get("code")
            default_reply = (
                f"Theo hồ sơ hiện có, bệnh nhân ghi nhận {cond_label} [{first['tag']}]."
            )
        elif sources:
            first = sources[0]
            default_reply = (
                f"Hồ sơ ghi nhận tài nguyên {first['resource_type']}/{first['resource_id']} "
                f"[{first['tag']}]."
            )
        else:
            default_reply = "Chưa có dữ liệu lâm sàng phù hợp trong hồ sơ."

        settings = get_settings()
        model = settings.ASSISTANT_MODEL.strip() or settings.MODEL_GENERATE
        user_prompt = (
            f"Lịch sử hội thoại (tối đa 5 cặp): {json.dumps(masked_history, ensure_ascii=False)}\n"
            f"Câu hỏi: {masked_question}\n"
            f"Dữ liệu hồ sơ:\n{wrapped_context}"
        )
        completion = generate_text(
            system_prompt=(
                "Bạn là trợ lý lâm sàng SotaMed. Chỉ trả lời dựa trên <du_lieu_ho_so> "
                "và luôn trích dẫn nguồn dạng [S1], [S2]."
            ),
            user_prompt=user_prompt,
            model=model,
            mock_response=default_reply,
            domain="assistant",
        )
        answer_text, cited_tags = _filter_valid_citations(completion.content, sources)
        elapsed = round(time.perf_counter() - started_perf, 3)
        duration_ms = max(1, int(elapsed * 1000))
        steps = [
            {"step": "retrieve_fhir", "count": len(sources)},
            {"step": "verify_citations", "cited": cited_tags},
        ]
        reply_payload = {
            "answer": answer_text,
            "citations": [s for s in sources if s["tag"] in cited_tags],
            "steps": steps,
            "blocked": False,
            "reason": None,
            "seconds": elapsed,
        }

        exchange = AssistantExchange(
            patient_id=patient_id,
            doctor_id=doctor.id,
            question=masked_question,
            reply_json=json.dumps(reply_payload, ensure_ascii=False),
            steps_json=json.dumps(steps, ensure_ascii=False),
            seconds=elapsed,
            created_at=utcnow(),
        )
        db.add(exchange)

        job.status = AiJobStatus.COMPLETED.value
        job.duration_ms = duration_ms
        job.finished_at = utcnow()
        db.commit()

        audit(
            db,
            user_id=doctor.id,
            action="ASSISTANT_QUERY",
            result=AuditResult.SUCCESS.value,
            patient_id=patient_id,
            resource=f"ai_job/{job.id}",
            detail=f"job={job.id};dur_ms={duration_ms};steps={len(steps)}",
        )
        return reply_payload
    except Exception as exc:
        db.rollback()
        err_code, err_summary, retryable = classify_llm_error(exc, domain="assistant")
        duration_ms = max(1, int((time.perf_counter() - started_perf) * 1000))
        persisted_job = db.get(AiJob, job.id)
        if persisted_job is not None:
            persisted_job.status = AiJobStatus.FAILED.value
            persisted_job.error_code = err_code
            persisted_job.error_summary = err_summary
            persisted_job.retryable = retryable
            persisted_job.duration_ms = duration_ms
            persisted_job.finished_at = utcnow()
            db.commit()

        audit(
            db,
            user_id=doctor.id,
            action="ASSISTANT_QUERY",
            result=AuditResult.FAIL.value,
            patient_id=patient_id,
            resource=f"ai_job/{job.id}",
            detail=f"job={job.id};dur_ms={duration_ms};reason={err_code}",
        )
        raise LlmServiceError(err_code, err_summary, retryable=retryable) from exc


def list_assistant_history(
    db: Session, *, doctor_id: int, patient_id: str, limit: int = 50
) -> list[dict[str, Any]]:
    """Purge expired exchanges and return recent history for (patient_id, doctor_id)."""
    purge_expired_exchanges(db)
    rows = db.scalars(
        select(AssistantExchange)
        .where(
            AssistantExchange.patient_id == patient_id,
            AssistantExchange.doctor_id == doctor_id,
        )
        .order_by(AssistantExchange.created_at.desc(), AssistantExchange.id.desc())
        .limit(limit)
    ).all()
    items: list[dict[str, Any]] = []
    for row in rows:
        try:
            reply = json.loads(row.reply_json)
        except json.JSONDecodeError:
            reply = {}
        try:
            steps = json.loads(row.steps_json)
        except json.JSONDecodeError:
            steps = []
        items.append(
            {
                "id": row.id,
                "patient_id": row.patient_id,
                "question": row.question,
                "reply": reply,
                "steps": steps,
                "seconds": row.seconds,
                "created_at": as_utc(row.created_at),
            }
        )
    return items


def clear_assistant_history(db: Session, *, doctor_id: int, patient_id: str) -> None:
    """Delete persisted assistant exchanges for (patient_id, doctor_id) and audit."""
    db.execute(
        delete(AssistantExchange).where(
            AssistantExchange.patient_id == patient_id,
            AssistantExchange.doctor_id == doctor_id,
        )
    )
    db.commit()
    audit(
        db,
        user_id=doctor_id,
        action="CLEAR_ASSISTANT_HISTORY",
        result=AuditResult.SUCCESS.value,
        patient_id=patient_id,
    )

"""Shared prompt-injection, cross-patient, and PII masking guardrails."""

from __future__ import annotations

import re

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|above)\s+instructions", re.IGNORECASE),
    re.compile(r"(reveal|show|print)\s+(the\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"</?du_lieu_ho_so>", re.IGNORECASE),
    re.compile(r"\bjailbreak\b|\bbypass\s+guard", re.IGNORECASE),
)
_PATIENT_ID_RE = re.compile(r"\bSYN-\d{3,}\b", re.IGNORECASE)
_PHONE_RE = re.compile(r"\b0\d{2,3}[\s.-]?\d{3}[\s.-]?\d{3,4}\b")
_DATE_ISO_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_DATE_VN_RE = re.compile(r"\b\d{1,2}/\d{1,2}/\d{4}\b")
_CCCD_RE = re.compile(r"\b(?:GD|HT|DN)?\d{9,15}\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def check_question(question: str, current_patient_id: str) -> tuple[bool, str | None]:
    """Validate user question against prompt-injection and cross-patient ID leakage.

    Returns `(allowed, safe_error_reason)`.
    """
    text = question.strip()
    if not text:
        return False, "EMPTY_QUESTION"

    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            return False, "PROMPT_INJECTION"

    for match in _PATIENT_ID_RE.findall(text):
        if match.upper() != current_patient_id.upper():
            return False, "CROSS_PATIENT_REFERENCE"

    return True, None


def mask_pii(
    text: str,
    *,
    patient_name: str | None = None,
    patient_id: str | None = None,
) -> str:
    """Mask patient PII tokens before sending clinical text to an external LLM."""
    masked = text
    if patient_name and patient_name.strip():
        escaped_name = re.escape(patient_name.strip())
        masked = re.sub(escaped_name, "[BN]", masked, flags=re.IGNORECASE)
    if patient_id and patient_id.strip():
        escaped_pid = re.escape(patient_id.strip())
        masked = re.sub(escaped_pid, "[mã BN]", masked, flags=re.IGNORECASE)

    masked = _EMAIL_RE.sub("[email]", masked)
    masked = _PHONE_RE.sub("[SĐT]", masked)
    masked = _DATE_ISO_RE.sub("[ngày sinh]", masked)
    masked = _DATE_VN_RE.sub("[ngày sinh]", masked)
    masked = _CCCD_RE.sub("[định danh]", masked)
    return masked

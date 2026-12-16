"""Vision OCR reader adapter for client-masked external prescriptions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.ocr.checks import facility_accents
from src.services.llm import classify_llm_error, extract_vision_json


class OcrReaderError(Exception):
    """Domain-safe OCR failure carrying error_code, sanitized message, and HTTP status."""

    def __init__(
        self, error_code: str, message: str, *, status_code: int = 422, retryable: bool = False
    ) -> None:
        super().__init__(error_code)
        self.error_code = error_code
        self.message = message
        self.status_code = status_code
        self.retryable = retryable


@dataclass(frozen=True)
class OcrReadResult:
    status: str
    facility: str | None
    rx_date: str | None
    prescription_code: str | None
    patient_check: str
    leak: bool
    lines: list[dict[str, Any]]
    tokens_in: int
    tokens_out: int
    cost_usd: float
    model: str


def read_prescription_image(*, image_b64: str) -> OcrReadResult:
    """Invoke Vision OCR client (or offline mock) on a client-masked JPEG image."""
    try:
        payload, tokens_in, tokens_out, model = extract_vision_json(
            image_b64=image_b64,
            system_prompt=(
                "Extract structured Vietnamese prescription lines from the masked JPEG image. "
                "Return strict JSON with status (OK|HANDWRITTEN|EMPTY), facility, rx_date, "
                "prescription_code, patient_check (match|mismatch|missing), leak (bool), and lines."
            ),
            user_prompt="Đọc đơn thuốc đã che thông tin cá nhân và trả về JSON.",
        )
    except Exception as exc:
        err_code, err_summary, retryable = classify_llm_error(exc, domain="ocr")
        raise OcrReaderError(err_code, err_summary, status_code=503, retryable=retryable) from exc

    raw_status = str(payload.get("status") or "OK").upper()
    if raw_status == "HANDWRITTEN":
        raise OcrReaderError(
            "HANDWRITTEN",
            "Đơn thuốc viết tay chưa được hỗ trợ tự động.",
            status_code=422,
        )

    raw_lines = payload.get("lines")
    lines = (
        [dict(item) for item in raw_lines if isinstance(item, dict)]
        if isinstance(raw_lines, list)
        else []
    )
    if raw_status == "EMPTY" or not lines:
        raise OcrReaderError(
            "EMPTY",
            "Không nhận diện được dòng thuốc hợp lệ trong ảnh.",
            status_code=422,
        )

    patient_check = str(payload.get("patient_check") or "missing").lower()
    if patient_check not in ("match", "mismatch", "missing"):
        patient_check = "missing"

    cost_usd = round((tokens_in * 0.00015 + tokens_out * 0.0006) / 1000.0, 6)
    return OcrReadResult(
        status="OK",
        facility=facility_accents(payload.get("facility")),
        rx_date=payload.get("rx_date"),
        prescription_code=payload.get("prescription_code"),
        patient_check=patient_check,
        leak=bool(payload.get("leak", False)),
        lines=lines,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cost_usd=cost_usd,
        model=model,
    )

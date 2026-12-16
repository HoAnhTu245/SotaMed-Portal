"""Configurable LLM & Vision client adapter with deterministic mock and Zero-PHI errors."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import httpx

from src.config import get_settings


class LlmServiceError(Exception):
    """Domain-safe LLM exception carrying standardized error_code and Zero-PHI summary."""

    def __init__(self, error_code: str, error_summary: str, *, retryable: bool = True) -> None:
        super().__init__(error_code)
        self.error_code = error_code
        self.error_summary = error_summary
        self.retryable = retryable


_SAFE_ERROR_SUMMARIES: dict[str, tuple[str, bool]] = {
    "SUMMARY_BLOCK_UNAVAILABLE": ("Khối tóm tắt lâm sàng tạm thời không khả dụng.", True),
    "SUMMARY_PIPELINE_ERROR": ("Lỗi xử lý pipeline tóm tắt lâm sàng.", True),
    "AI_JOB_TIMEOUT": ("Tác vụ bị gián đoạn hoặc quá thời gian chờ xử lý.", True),
    "FHIR_FETCH": ("Không thể truy xuất dữ liệu FHIR từ kho lưu trữ.", True),
    "VALIDATION_FAILED": ("Dữ liệu đầu ra không đạt kiểm tra hợp lệ.", False),
    "ASSISTANT_TIMEOUT": ("Trợ lý lâm sàng quá thời gian chờ phản hồi.", True),
    "ASSISTANT_UPSTREAM_ERROR": ("Lỗi kết nối tới dịch vụ mô hình trợ lý.", True),
    "ASSISTANT_FALLBACK": ("Trợ lý chuyển sang chế độ trả lời dự phòng.", False),
    "ASSISTANT_LLM_ERROR": ("Không thể xử lý câu hỏi với mô hình AI.", True),
    "OPENAI_AUTH": ("Lỗi xác thực khóa API dịch vụ OCR.", False),
    "OPENAI_MODEL": ("Mô hình OCR cấu hình không khả dụng.", False),
    "OPENAI_PERMISSION": ("Không có quyền truy cập dịch vụ OCR.", False),
    "OPENAI_QUOTA": ("Hết hạn mức gọi dịch vụ OCR.", True),
    "OPENAI_UPSTREAM": ("Lỗi máy chủ dịch vụ OCR.", True),
    "OPENAI_TIMEOUT": ("Quá thời gian chờ phản hồi dịch vụ OCR.", True),
    "OPENAI_CONNECTION": ("Không thể kết nối tới dịch vụ OCR.", True),
    "OPENAI_OUTPUT": ("Đầu ra OCR không đúng định dạng yêu cầu.", True),
    "OCR_INTERNAL": ("Lỗi nội bộ trong quá trình đọc đơn thuốc.", True),
}


def classify_llm_error(exc: Exception, *, domain: str = "summary") -> tuple[str, str, bool]:
    """Map arbitrary exceptions into safe (error_code, error_summary, retryable) without PHI."""
    if isinstance(exc, LlmServiceError):
        return exc.error_code, exc.error_summary, exc.retryable

    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        code = {
            "summary": "AI_JOB_TIMEOUT",
            "assistant": "ASSISTANT_TIMEOUT",
            "ocr": "OPENAI_TIMEOUT",
        }.get(domain, "AI_JOB_TIMEOUT")
        summary, retryable = _SAFE_ERROR_SUMMARIES[code]
        return code, summary, retryable

    if isinstance(exc, (ConnectionError, httpx.ConnectError)):
        code = {
            "summary": "SUMMARY_BLOCK_UNAVAILABLE",
            "assistant": "ASSISTANT_UPSTREAM_ERROR",
            "ocr": "OPENAI_CONNECTION",
        }.get(domain, "SUMMARY_BLOCK_UNAVAILABLE")
        summary, retryable = _SAFE_ERROR_SUMMARIES[code]
        return code, summary, retryable

    if isinstance(exc, PermissionError):
        code = "OPENAI_AUTH" if domain == "ocr" else "SUMMARY_PIPELINE_ERROR"
        summary, retryable = _SAFE_ERROR_SUMMARIES[code]
        return code, summary, retryable

    if isinstance(exc, (ValueError, json.JSONDecodeError)):
        code = {
            "summary": "VALIDATION_FAILED",
            "assistant": "ASSISTANT_LLM_ERROR",
            "ocr": "OPENAI_OUTPUT",
        }.get(domain, "VALIDATION_FAILED")
        summary, retryable = _SAFE_ERROR_SUMMARIES[code]
        return code, summary, retryable

    if isinstance(exc, httpx.HTTPStatusError):
        status_code = exc.response.status_code
        if domain == "ocr":
            if status_code == 401:
                code = "OPENAI_AUTH"
            elif status_code == 403:
                code = "OPENAI_PERMISSION"
            elif status_code == 404:
                code = "OPENAI_MODEL"
            elif status_code == 429:
                code = "OPENAI_QUOTA"
            else:
                code = "OPENAI_UPSTREAM"
        elif domain == "assistant":
            code = "ASSISTANT_UPSTREAM_ERROR"
        else:
            code = "SUMMARY_BLOCK_UNAVAILABLE"
        summary, retryable = _SAFE_ERROR_SUMMARIES[code]
        return code, summary, retryable

    fallback_code = {
        "summary": "SUMMARY_PIPELINE_ERROR",
        "assistant": "ASSISTANT_LLM_ERROR",
        "ocr": "OCR_INTERNAL",
    }.get(domain, "SUMMARY_PIPELINE_ERROR")
    summary, retryable = _SAFE_ERROR_SUMMARIES[fallback_code]
    return fallback_code, summary, retryable


@dataclass(frozen=True)
class LlmCompletionResult:
    content: str
    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    from_mock: bool = True


def _openai_chat_completion(
    *,
    messages: list[dict[str, Any]],
    model: str,
    temperature: float = 0.2,
    timeout_seconds: float = 20.0,
) -> LlmCompletionResult:
    settings = get_settings()
    base_url = (settings.OPENAI_BASE_URL or "https://api.openai.com/v1").rstrip("/")
    headers = {
        "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    with httpx.Client(timeout=timeout_seconds) as client:
        resp = client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()

    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise ValueError("Empty choices from LLM response")
    message = choices[0].get("message") or {}
    content = str(message.get("content") or "")
    usage = data.get("usage") or {}
    return LlmCompletionResult(
        content=content,
        model=str(data.get("model") or model),
        tokens_in=int(usage.get("prompt_tokens") or 0),
        tokens_out=int(usage.get("completion_tokens") or 0),
        from_mock=False,
    )


def generate_text(
    *,
    system_prompt: str,
    user_prompt: str,
    model: str | None = None,
    mock_response: str = "",
    domain: str = "summary",
) -> LlmCompletionResult:
    """Execute text completion via OpenAI-compatible HTTP endpoint or deterministic offline mock."""
    settings = get_settings()
    target_model = model or settings.MODEL_GENERATE

    # Check simulated fault injection in non-production environments
    if settings.APP_ENV != "production" and settings.SUMMARY_FAULT and domain == "summary":
        fault = settings.SUMMARY_FAULT.strip().lower()
        if fault in ("extract", "history", "last_visit", "pipeline"):
            raise LlmServiceError(
                "SUMMARY_PIPELINE_ERROR",
                _SAFE_ERROR_SUMMARIES["SUMMARY_PIPELINE_ERROR"][0],
                retryable=True,
            )

    if settings.OPENAI_API_KEY.strip() and (
        domain != "summary" or settings.SUMMARY_LLM_MODE == "live"
    ):
        return _openai_chat_completion(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            model=target_model,
            temperature=settings.LLM_TEMPERATURE,
            timeout_seconds=float(settings.SUMMARY_WAIT_SECONDS),
        )

    return LlmCompletionResult(
        content=mock_response,
        model=f"mock/{target_model}",
        tokens_in=max(1, len(user_prompt) // 4),
        tokens_out=max(1, len(mock_response) // 4),
        from_mock=True,
    )


def extract_vision_json(
    *,
    image_b64: str,
    system_prompt: str,
    user_prompt: str,
    model: str | None = None,
    mock_payload: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], int, int, str]:
    """Execute vision OCR extraction via OpenAI-compatible API or deterministic offline mock."""
    settings = get_settings()
    target_model = model or settings.OCR_RX_MODEL

    if settings.OPENAI_API_KEY.strip():
        result = _openai_chat_completion(
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
                        },
                    ],
                },
            ],
            model=target_model,
            temperature=0.0,
            timeout_seconds=20.0,
        )
        parsed = json.loads(result.content)
        if not isinstance(parsed, dict):
            raise ValueError("Vision OCR response must be a JSON object")
        return parsed, result.tokens_in, result.tokens_out, result.model

    payload = mock_payload or {
        "status": "OK",
        "facility": "Phòng khám Đa khoa Khu vực",
        "rx_date": "2026-12-10",
        "prescription_code": "RX-MOCK-001",
        "patient_check": "match",
        "leak": False,
        "lines": [
            {
                "drug": "Metformin 500mg",
                "dose": "1 viên x 2 lần/ngày",
                "duration": "30 ngày",
                "uncertain": False,
            }
        ],
    }
    return payload, 120, 48, f"mock/{target_model}"

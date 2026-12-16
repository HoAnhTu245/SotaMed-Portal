"""JPEG SOF validation, image size checks, date parsing, and Rx line sanity checks."""

from __future__ import annotations

import base64
import binascii
from datetime import date, datetime
from typing import Any

MAX_RX_IMAGE_BYTES = 3 * 1024 * 1024  # 3 MB

_SOF_MARKERS = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB})


class RxImageValidationError(Exception):
    """Raised when a masked prescription image fails JPEG/size validation."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(error_code)
        self.error_code = error_code
        self.message = message


def _strip_data_url_prefix(image_b64: str) -> str:
    raw = image_b64.strip()
    if raw.startswith("data:"):
        _, _, remainder = raw.partition(",")
        return remainder.strip()
    return raw


def parse_jpeg_dimensions(data: bytes) -> tuple[int, int]:
    """Parse JPEG SOF marker to extract (width, height) and verify valid JPEG structure."""
    if len(data) < 4 or data[0:2] != b"\xff\xd8":
        raise RxImageValidationError("NON_JPEG", "Chỉ hỗ trợ ảnh định dạng JPEG.")

    idx = 2
    length = len(data)
    while idx < length - 1:
        if data[idx] != 0xFF:
            idx += 1
            continue
        while idx < length and data[idx] == 0xFF:
            idx += 1
        if idx >= length:
            break
        marker = data[idx]
        idx += 1

        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7 or marker == 0x01:
            continue
        if idx + 2 > length:
            break
        seg_len = int.from_bytes(data[idx : idx + 2], "big")
        if seg_len < 2 or idx + seg_len > length:
            raise RxImageValidationError("INVALID_IMAGE", "Tệp ảnh JPEG không hợp lệ hoặc bị hỏng.")

        if marker in _SOF_MARKERS:
            if idx + 7 > length:
                raise RxImageValidationError("INVALID_IMAGE", "Header JPEG không đầy đủ.")
            height = int.from_bytes(data[idx + 3 : idx + 5], "big")
            width = int.from_bytes(data[idx + 5 : idx + 7], "big")
            if width <= 0 or height <= 0:
                raise RxImageValidationError("INVALID_IMAGE", "Kích thước ảnh không hợp lệ.")
            return width, height

        if marker == 0xDA:  # Start of Scan before SOF
            break
        idx += seg_len

    raise RxImageValidationError("INVALID_IMAGE", "Không tìm thấy khung ảnh JPEG (SOF) hợp lệ.")


def decode_and_validate_jpeg(image_b64: str) -> tuple[bytes, int, int]:
    """Decode base64 JPEG payload and enforce <= 3 MB and valid SOF header."""
    cleaned = _strip_data_url_prefix(image_b64)
    if not cleaned:
        raise RxImageValidationError("INVALID_IMAGE", "Dữ liệu ảnh trống.")
    try:
        raw_bytes = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise RxImageValidationError("INVALID_IMAGE", "Chuỗi base64 ảnh không hợp lệ.") from exc

    if len(raw_bytes) > MAX_RX_IMAGE_BYTES:
        raise RxImageValidationError("IMAGE_TOO_LARGE", "Kích thước ảnh vượt quá giới hạn 3 MB.")

    width, height = parse_jpeg_dimensions(raw_bytes)
    return raw_bytes, width, height


def parse_rx_date(value: str | None) -> date | None:
    """Parse ISO YYYY-MM-DD or Vietnamese dd/mm/yyyy date string."""
    if not value or not value.strip():
        return None
    text = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def facility_accents(name: str | None) -> str | None:
    """Normalize common unaccented Vietnamese medical facility prefixes."""
    if not name or not name.strip():
        return None
    cleaned = name.strip()
    replacements = {
        "Benh vien": "Bệnh viện",
        "Phong kham": "Phòng khám",
        "Trung tam y te": "Trung tâm y tế",
    }
    for src, dst in replacements.items():
        if cleaned.lower().startswith(src.lower()):
            return dst + cleaned[len(src) :]
    return cleaned


def has_uncertain_marker(lines: list[dict[str, Any]]) -> bool:
    """Return True if any prescription line retains an unresolved [?] uncertainty marker."""
    for line in lines:
        if line.get("uncertain"):
            return True
        for val in line.values():
            if isinstance(val, str) and "[?]" in val:
                return True
    return False

"""Base64 text/plain and text/html DocumentReference attachment decoder."""

from __future__ import annotations

import base64
import html
import re
from typing import Any

_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"[ \t]+\n|\n{3,}")


def _decode_bytes(raw_bytes: bytes) -> str:
    for encoding in ("utf-8", "cp1258", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def decode_document_reference_text(raw: dict[str, Any]) -> str | None:
    """Decode base64 text/plain or text/html content from a FHIR DocumentReference."""
    if raw.get("resourceType") != "DocumentReference":
        return None
    contents = raw.get("content")
    if not isinstance(contents, list):
        return None

    for item in contents:
        if not isinstance(item, dict):
            continue
        attachment = item.get("attachment")
        if not isinstance(attachment, dict):
            continue
        data_b64 = attachment.get("data")
        if not isinstance(data_b64, str) or not data_b64.strip():
            continue
        content_type = str(attachment.get("contentType") or "text/plain").lower()
        try:
            decoded_bytes = base64.b64decode(data_b64, validate=False)
        except Exception:
            continue
        text = _decode_bytes(decoded_bytes)
        if "html" in content_type:
            text = _TAG_RE.sub(" ", text)
            text = html.unescape(text)
        text = _WHITESPACE_RE.sub("\n", text).strip()
        if text:
            return text
    return None

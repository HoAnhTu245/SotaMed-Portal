"""DoctorEdits Pydantic schema and Locked Labs / Source Authority validation."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

MAX_DOCTOR_EDITS_BYTES = 2 * 1024 * 1024  # 2 MB


class DoctorEditBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=120)
    column: Literal["left", "right"] = "right"
    entries: list[dict[str, Any]] = Field(default_factory=list, max_length=200)


class DoctorEdits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    blocks: list[DoctorEditBlock] = Field(min_length=1, max_length=30)


def validate_and_apply_edits(
    *,
    base_payload: dict[str, Any],
    edits: DoctorEdits,
) -> dict[str, Any]:
    """Validate Locked Labs + Source Authority rules and produce updated payload."""
    serialized_size = len(edits.model_dump_json().encode("utf-8"))
    if serialized_size > MAX_DOCTOR_EDITS_BYTES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="DoctorEdits payload exceeds 2 MB limit",
        )

    # Locked Labs Rule: 'Chỉ số' / 'labs' block cannot be added, altered, or deleted via edits
    for block in edits.blocks:
        if block.title.strip().lower() in ("chỉ số", "labs"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Locked labs block ('Chỉ số') cannot be modified",
            )

    # Source Authority Rule: every cited SourceRef must exist in base_payload['sources']
    known_sources: dict[tuple[str, str, int], dict[str, Any]] = {}
    for src in base_payload.get("sources") or []:
        if isinstance(src, dict) and {"resource_type", "resource_id", "version_id"} <= src.keys():
            key = (str(src["resource_type"]), str(src["resource_id"]), int(src["version_id"]))
            known_sources[key] = {
                "resource_type": key[0],
                "resource_id": key[1],
                "version_id": key[2],
            }

    canonical_blocks: list[dict[str, Any]] = []
    for block in edits.blocks:
        cleaned_entries: list[dict[str, Any]] = []
        for entry in block.entries:
            entry_copy = dict(entry)
            entry_copy.pop("original", None)
            src = entry_copy.get("source")
            if src is not None:
                if not isinstance(src, dict) or not (
                    {"resource_type", "resource_id", "version_id"} <= src.keys()
                ):
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Invalid SourceRef structure in edit entry",
                    )
                key = (
                    str(src["resource_type"]),
                    str(src["resource_id"]),
                    int(src["version_id"]),
                )
                if key not in known_sources:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="SourceRef is not present in base summary sources",
                    )
                entry_copy["source"] = known_sources[key]
            cleaned_entries.append(entry_copy)

        canonical_blocks.append(
            {
                "title": block.title.strip(),
                "column": block.column,
                "entries": cleaned_entries,
            }
        )

    updated_payload = json.loads(json.dumps(base_payload))
    updated_payload["history"] = {"blocks": canonical_blocks}
    return updated_payload

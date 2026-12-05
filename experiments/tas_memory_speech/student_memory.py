"""Render merged student records into the per-student memory file.

The output is what the FilesystemBackend serves at /memories/AGENTS.md, so the
probe agent reads the same content the production adapter would load.
Evidence spans refer to the raw transcripts stored per session; the file
itself stays deterministic and human-readable.
"""

from __future__ import annotations

import json

HEADER = "# 学生记忆（自动生成，仅供助教参考）"
ARCHIVED_HEADER = "# 归档记忆（已过期或已被替代）"


def _render(records: list, header: str) -> str:
    lines: list[str] = [header, ""]
    for record in records:
        item = record.as_dict() if hasattr(record, "as_dict") else record
        lines.append(
            f"## {item['type']} | {item['key']} | {item['status']} | confidence={item['confidence']}"
        )
        if item.get("superseded_by"):
            lines.append(f"- superseded_by: {item['superseded_by']}")
        fields = {key: source for key, source in item.get("sources", {}).items() if "fields" in source}
        if fields:
            lines.append(f"- field_evidence: {json.dumps(fields, ensure_ascii=False)}")
        if item["evidence"]:
            lines.append(f"- evidence: {json.dumps(item['evidence'], ensure_ascii=False)}")
        lines.append(f"- value: {json.dumps(item['value'], ensure_ascii=False)}")
        lines.append(f"- updated_at: {item['updated_at']}")
        if item.get("expires_at"):
            lines.append(f"- expires_at: {item['expires_at']}")
        lines.append("")
    return "\n".join(lines)


def records_to_markdown(records: list) -> str:
    live = _render([record for record in records if record.status == "active"], HEADER)
    pending = [record for record in records if record.status == "needs_review"]
    if pending:
        live += "\n" + _render(pending, "# 待验证（仍需学习证据）")
    return live


def archived_to_markdown(records: list) -> str:
    archived = [record for record in records if record.status in {"expired", "superseded"}]
    return _render(archived, ARCHIVED_HEADER)

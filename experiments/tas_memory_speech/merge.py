"""Deterministic ADD / UPDATE / SUPERSEDE / NOOP merge for student memory.

The model proposes operations; this module decides what is allowed. Old
evidence is never deleted: superseded records stay in the list. Operations
whose target cannot be resolved are skipped and reported in the diff instead
of aborting the whole batch.
"""

from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from events import GRADED_EXERCISE, Event
from schemas import SchemaError, validate_pm
from sim import near_dup, value_text


class MergeError(ValueError):
    """Raised when a merge operation cannot be applied deterministically."""


MAX_ACTIVE_PER_KEY = 5
ONEOFF_TTL_DAYS = 14


@dataclass
class Record:
    record_id: str
    type: str
    key: str
    value: Any
    confidence: float
    evidence: list[list[int]] = field(default_factory=list)
    status: str = "active"
    updated_at: str = ""
    superseded_by: str | None = None
    expires_at: str | None = None
    sources: dict[str, dict] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "record_id": self.record_id,
            "type": self.type,
            "key": self.key,
            "value": copy.deepcopy(self.value),
            "confidence": self.confidence,
            "evidence": copy.deepcopy(self.evidence),
            "status": self.status,
            "updated_at": self.updated_at,
            "superseded_by": self.superseded_by,
            "expires_at": self.expires_at,
            **({"sources": copy.deepcopy(self.sources)} if self.sources else {}),
        }


def _now(value: str | None) -> str:
    return value or datetime.now(UTC).isoformat()


def _union_evidence(*groups: list[list[int]]) -> list[list[int]]:
    merged: list[list[int]] = []
    seen: set[tuple[int, int]] = set()
    for group in groups:
        for start, end in group:
            pair = (start, end)
            if pair not in seen:
                seen.add(pair)
                merged.append([start, end])
    return merged


def _normalize_evidence(evidence: list) -> list[list[int]]:
    if len(evidence) == 2 and all(type(value) is int for value in evidence):
        return [list(evidence)]
    return copy.deepcopy(evidence)


def _status_for(value: Any) -> str:
    if isinstance(value, dict):
        if value.get("duration") == "recurring":
            return "active"
        if value.get("needs_review") is True:
            return "needs_review"
        if value.get("status") in {"needs_review", "unverified"}:
            return "needs_review"
        if value.get("duration") == "one_off":
            return "needs_review"
    return "active"


def _new_record(op: dict, now: str, evidence: list[list[int]]) -> Record:
    value = copy.deepcopy(op.get("value"))
    expires_at = None
    if op["type"] == "support" and isinstance(value, dict) and value.get("duration") == "one_off":
        expires_at = (datetime.fromisoformat(now) + timedelta(days=ONEOFF_TTL_DAYS)).isoformat()
    return Record(
        record_id="rec_" + uuid.uuid4().hex[:16],
        type=op["type"],
        key=op["key"],
        value=value,
        confidence=float(op["confidence"]),
        evidence=evidence,
        status=_status_for(value),
        updated_at=now,
        expires_at=expires_at,
    )


def apply_ops(
    records: list[Record],
    ops: list[dict],
    *,
    now: str | None = None,
    event: Event | None = None,
) -> tuple[list[Record], list[dict]]:
    """Apply validated P-M operations and return the new record list plus a diff."""
    try:
        validate_pm({"ops": ops}, text_len=len(event.text) if event else None)
    except SchemaError as exc:
        raise MergeError(str(exc)) from exc

    stamp = _now(now)
    result = [replace(record, evidence=copy.deepcopy(record.evidence),
                      sources=copy.deepcopy(record.sources)) for record in records]
    diff: list[dict] = []

    def bind_source(record: Record, spans: list[list[int]]) -> None:
        if event is not None and event.source == GRADED_EXERCISE:
            record.sources[event.event_id] = {
                "session_id": event.session_id, "submission_id": event.submission["submission_id"],
                "fields": [f"submission.{key}" for key in ("question_id", "question", "answer", "correct", "support")],
            }
        elif event is not None:
            source = record.sources.setdefault(event.event_id, {"session_id": event.session_id, "spans": []})
            source["spans"] = _union_evidence(source["spans"], spans)

    def active_for(record_id: str) -> Record | None:
        return next(
            (r for r in result if r.record_id == record_id and r.status != "superseded"),
            None,
        )

    def active_key(record_type: str, key: str) -> list[Record]:
        return [r for r in result if r.type == record_type and r.key == key and r.status == "active"]

    def near_dup_twin(op: dict) -> Record | None:
        if op["type"] != "support":
            return None
        text = value_text(op.get("value"))
        for record in result:
            if record.type != "support" or record.status not in {"active", "needs_review"}:
                continue
            if near_dup(value_text(record.value), text):
                return record
        return None

    for op in ops:
        kind = op["op"]
        if kind == "NOOP":
            diff.append({"op": kind, "record_id": None, "applied": False, "reason": "noop"})
            continue

        evidence = _normalize_evidence(copy.deepcopy(op.get("evidence", [])))
        if kind == "ADD":
            same = active_key(op["type"], op["key"])
            duplicate = next((record for record in same if record.value == op.get("value")), None)
            if duplicate is not None:
                previous = duplicate.sources.get(event.event_id) if event is not None else None
                if event is not None and (previous is None or any(span not in previous.get("spans", []) for span in evidence)):
                    duplicate.evidence = _union_evidence(duplicate.evidence, evidence)
                    bind_source(duplicate, evidence)
                    duplicate.updated_at = stamp
                    diff.append({"op": "UPDATE", "record_id": duplicate.record_id,
                                 "applied": True, "reason": "same value, additional evidence"})
                    continue
                diff.append({"op": kind, "record_id": None, "applied": False, "reason": "duplicate"})
                continue
            twin = near_dup_twin(op)
            if twin is not None:
                merged = copy.deepcopy(op.get("value"))
                independent_session = event is None or any(
                    source["session_id"] != event.session_id for source in twin.sources.values()
                )
                if isinstance(merged, dict) and (independent_session or twin.status == "active"):
                    merged["duration"] = "recurring"
                twin.value = merged
                twin.confidence = max(twin.confidence, float(op["confidence"]))
                twin.evidence = _union_evidence(twin.evidence, evidence)
                bind_source(twin, evidence)
                twin.status = _status_for(merged)
                twin.updated_at = stamp
                if twin.status == "active":
                    twin.expires_at = None
                diff.append({
                    "op": "UPDATE",
                    "record_id": twin.record_id,
                    "applied": True,
                    "reason": "near-duplicate merged",
                })
                continue
            for record in same:
                if record.value != op.get("value"):
                    record.status = "needs_review"
            new = _new_record(op, stamp, evidence)
            bind_source(new, evidence)
            result.append(new)
            diff.append({"op": kind, "record_id": new.record_id, "applied": True, "reason": op.get("reason", "")})
            continue

        record = active_for(op.get("record_id", ""))
        if record is None:
            diff.append({
                "op": kind,
                "record_id": op.get("record_id"),
                "applied": False,
                "reason": "target missing or not active",
            })
            continue

        if kind == "UPDATE":
            record.value = copy.deepcopy(op.get("value"))
            record.confidence = float(op["confidence"])
            record.evidence = _union_evidence(record.evidence, evidence)
            bind_source(record, evidence)
            record.status = _status_for(record.value)
            if record.status == "active":
                record.expires_at = None
            record.updated_at = stamp
            diff.append({"op": kind, "record_id": record.record_id, "applied": True, "reason": op.get("reason", "")})
            continue

        if kind == "SUPERSEDE":
            new = _new_record(op, stamp, _union_evidence(record.evidence, evidence))
            new.sources = copy.deepcopy(record.sources)
            bind_source(new, evidence)
            record.status = "superseded"
            record.superseded_by = new.record_id
            record.updated_at = stamp
            result.append(new)
            diff.append({"op": kind, "record_id": new.record_id, "applied": True, "reason": op.get("reason", "")})
            continue

        raise MergeError(f"unsupported op: {kind}")

    _expire_old(result, stamp, diff)
    _enforce_cap(result, stamp, diff)
    return result, diff


def _expire_old(records: list[Record], stamp: str, diff: list[dict]) -> None:
    for record in records:
        if record.status == "needs_review" and record.expires_at and record.expires_at <= stamp:
            record.status = "expired"
            diff.append({
                "op": "EXPIRE",
                "record_id": record.record_id,
                "applied": True,
                "reason": "one-off expired",
            })


def _enforce_cap(records: list[Record], stamp: str, diff: list[dict]) -> None:
    groups: dict[tuple[str, str], list[Record]] = {}
    for record in records:
        if record.status == "active":
            groups.setdefault((record.type, record.key), []).append(record)
    for group in groups.values():
        if len(group) <= MAX_ACTIVE_PER_KEY:
            continue
        group.sort(key=lambda item: item.updated_at)
        for record in group[: len(group) - MAX_ACTIVE_PER_KEY]:
            record.status = "superseded"
            record.updated_at = stamp
            diff.append({
                "op": "SUPERSEDE",
                "record_id": record.record_id,
                "applied": True,
                "reason": "active cap exceeded",
            })

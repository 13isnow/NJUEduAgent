"""Schema checks for the P-D / P-L / P-M extraction prompts.

The experiment treats model output as untrusted input: every field that can
drive a memory write is validated before use. No model calls happen here.
"""

from __future__ import annotations

from typing import Any


class SchemaError(ValueError):
    """Raised when an extraction payload violates the frozen schema."""


PD_TOP = {
    "current_intent",
    "referents",
    "student_viewpoints",
    "repairs",
    "dialogue_progress",
    "interaction_state",
    "unresolved",
    "evidence_refs",
}

PL_TOP = {
    "goals_background",
    "history_progress",
    "knowledge_ability",
    "misconceptions",
    "support_effects",
    "growth_followups",
    "current_state",
    "trajectory",
    "report_evidence",
    "needs_review",
}

PM_TOP = {"ops"}
PM_OPS = {"ADD", "UPDATE", "SUPERSEDE", "NOOP"}
RECORD_TYPES = {"profile", "progress", "knowledge", "misconception", "support", "growth", "state"}


def _dict(obj: Any, name: str) -> dict:
    if not isinstance(obj, dict):
        msg = f"{name} must be an object"
        raise SchemaError(msg)
    return obj


def _exact(obj: dict, keys: set[str], name: str) -> None:
    missing = keys - obj.keys()
    extra = obj.keys() - keys
    if missing or extra:
        msg = f"{name} keys mismatch: missing={sorted(missing)} extra={sorted(extra)}"
        raise SchemaError(msg)


def _list(obj: dict, key: str, name: str) -> list:
    value = obj.get(key)
    if not isinstance(value, list):
        msg = f"{name}.{key} must be a list"
        raise SchemaError(msg)
    return value


def _evidence(pairs: Any, name: str, text_len: int | None = None) -> None:
    if not isinstance(pairs, list):
        msg = f"{name} must be a [start, end] pair or a list of pairs"
        raise SchemaError(msg)
    if not pairs:
        return
    # The prompt shows a single pair; some models return a list of pairs.
    if len(pairs) == 2 and all(type(value) is int for value in pairs):
        pairs = [pairs]
    for pair in pairs:
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or type(pair[0]) is not int
            or type(pair[1]) is not int
            or pair[0] < 0
            or pair[1] < pair[0]
        ):
            msg = f"{name} has an invalid span: {pair!r}"
            raise SchemaError(msg)
        if text_len is not None and pair[1] > text_len:
            msg = f"{name} span {pair!r} exceeds text length {text_len}"
            raise SchemaError(msg)


def validate_pd(obj: Any, text_len: int | None = None) -> dict:
    """Validate a P-D (Dalton turn) payload."""
    obj = _dict(obj, "P-D")
    _exact(obj, PD_TOP, "P-D")

    intent = _dict(obj["current_intent"], "current_intent")
    for key in ("question", "scope"):
        if not isinstance(intent.get(key), str):
            msg = f"current_intent.{key} must be a string"
            raise SchemaError(msg)
    if not isinstance(intent.get("answer_requirements"), list):
        msg = "current_intent.answer_requirements must be a list"
        raise SchemaError(msg)

    for i, ref in enumerate(_list(obj, "referents", "P-D")):
        ref = _dict(ref, f"referents[{i}]")
        if not isinstance(ref.get("surface"), str):
            msg = f"referents[{i}].surface must be a string"
            raise SchemaError(msg)
        if not isinstance(ref.get("unresolved"), bool):
            msg = f"referents[{i}].unresolved must be a bool"
            raise SchemaError(msg)
        _evidence(ref.get("evidence", []), f"referents[{i}].evidence", text_len)

    for i, claim in enumerate(_list(obj, "student_viewpoints", "P-D")):
        claim = _dict(claim, f"student_viewpoints[{i}]")
        if claim.get("kind") not in {"conclusion", "reason", "hypothesis", "uncertainty", "report"}:
            msg = f"student_viewpoints[{i}].kind is invalid"
            raise SchemaError(msg)
        if claim.get("speaker") not in {"student", "historical_role"}:
            msg = f"student_viewpoints[{i}].speaker is invalid"
            raise SchemaError(msg)
        _evidence(claim.get("evidence", []), f"student_viewpoints[{i}].evidence", text_len)

    for i, repair in enumerate(_list(obj, "repairs", "P-D")):
        repair = _dict(repair, f"repairs[{i}]")
        if repair.get("type") not in {"correction", "supplement", "alternative"}:
            msg = f"repairs[{i}].type is invalid"
            raise SchemaError(msg)
        for key in ("before", "after"):
            if not isinstance(repair.get(key), str):
                msg = f"repairs[{i}].{key} must be a string"
                raise SchemaError(msg)
        _evidence(repair.get("evidence", []), f"repairs[{i}].evidence", text_len)

    progress = _dict(obj["dialogue_progress"], "dialogue_progress")
    for key in ("explained", "asked", "student_answered", "owed_explanation"):
        if not isinstance(progress.get(key), list):
            msg = f"dialogue_progress.{key} must be a list"
            raise SchemaError(msg)

    state = _dict(obj["interaction_state"], "interaction_state")
    for key in ("request_repeat", "not_heard", "confused", "answer_stopped", "playback_completed"):
        if not isinstance(state.get(key), bool):
            msg = f"interaction_state.{key} must be a bool"
            raise SchemaError(msg)
    if not isinstance(state.get("text_cues"), list):
        msg = "interaction_state.text_cues must be a list"
        raise SchemaError(msg)
    _evidence(state.get("evidence", []), "interaction_state.evidence", text_len)

    if not isinstance(obj["unresolved"], list):
        msg = "unresolved must be a list"
        raise SchemaError(msg)
    _evidence(obj["evidence_refs"], "evidence_refs", text_len)
    return obj


def validate_pl(obj: Any, text_len: int | None = None) -> dict:
    """Validate a P-L (learning session) payload."""
    obj = _dict(obj, "P-L")
    _exact(obj, PL_TOP, "P-L")

    goals = _dict(obj["goals_background"], "goals_background")
    for key in ("learning_goal",):
        if not isinstance(goals.get(key), str):
            msg = f"goals_background.{key} must be a string"
            raise SchemaError(msg)
    for key in ("prerequisites", "self_declared_needs"):
        if not isinstance(goals.get(key), list):
            msg = f"goals_background.{key} must be a list"
            raise SchemaError(msg)

    for i, item in enumerate(_list(obj, "knowledge_ability", "P-L")):
        item = _dict(item, f"knowledge_ability[{i}]")
        if item.get("level") not in {"recall", "explain", "apply", "transfer", "reason_with_evidence"}:
            msg = f"knowledge_ability[{i}].level is invalid"
            raise SchemaError(msg)
        if item.get("support") not in {"none", "hint", "example", "diagram", "answer"}:
            msg = f"knowledge_ability[{i}].support is invalid"
            raise SchemaError(msg)
        if item.get("source") not in {"self_report", "observed", "inferred"}:
            msg = f"knowledge_ability[{i}].source is invalid"
            raise SchemaError(msg)
        _evidence(item.get("evidence", []), f"knowledge_ability[{i}].evidence", text_len)

    for i, item in enumerate(_list(obj, "misconceptions", "P-L")):
        item = _dict(item, f"misconceptions[{i}]")
        if item.get("status") not in {"active", "corrected", "needs_review"}:
            msg = f"misconceptions[{i}].status is invalid"
            raise SchemaError(msg)
        _evidence(item.get("evidence", []), f"misconceptions[{i}].evidence", text_len)

    for i, item in enumerate(_list(obj, "support_effects", "P-L")):
        item = _dict(item, f"support_effects[{i}]")
        if item.get("support_type") not in {"hint", "example", "diagram", "pace", "modality"}:
            msg = f"support_effects[{i}].support_type is invalid"
            raise SchemaError(msg)
        _evidence(item.get("evidence", []), f"support_effects[{i}].evidence", text_len)

    for i, item in enumerate(_list(obj, "trajectory", "P-L")):
        item = _dict(item, f"trajectory[{i}]")
        for key in ("before", "after", "reason"):
            if not isinstance(item.get(key), str):
                msg = f"trajectory[{i}].{key} must be a string"
                raise SchemaError(msg)
        _evidence(item.get("evidence", []), f"trajectory[{i}].evidence", text_len)

    for i, item in enumerate(_list(obj, "report_evidence", "P-L")):
        item = _dict(item, f"report_evidence[{i}]")
        for key in ("event_id", "task", "student_said_or_did", "help_received"):
            if not isinstance(item.get(key), str):
                msg = f"report_evidence[{i}].{key} must be a string"
                raise SchemaError(msg)
        _evidence(item.get("evidence", []), f"report_evidence[{i}].evidence", text_len)

    for key in ("current_state", "needs_review"):
        _list(obj, key, "P-L")
    return obj


def validate_pm(obj: Any, text_len: int | None = None) -> dict:
    """Validate a P-M merge payload."""
    obj = _dict(obj, "P-M")
    _exact(obj, PM_TOP, "P-M")
    ops = _list(obj, "ops", "P-M")
    for i, op in enumerate(ops):
        op = _dict(op, f"ops[{i}]")
        if op.get("op") not in PM_OPS:
            msg = f"ops[{i}].op is invalid"
            raise SchemaError(msg)
        if op["op"] == "NOOP":
            continue
        if op.get("type") not in RECORD_TYPES:
            msg = f"ops[{i}].type is invalid"
            raise SchemaError(msg)
        if not isinstance(op.get("key"), str) or not op.get("key"):
            msg = f"ops[{i}].key must be a non-empty string"
            raise SchemaError(msg)
        confidence = op.get("confidence")
        if not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            msg = f"ops[{i}].confidence must be in [0, 1]"
            raise SchemaError(msg)
        _evidence(op.get("evidence", []), f"ops[{i}].evidence", text_len)
        if op["op"] in {"UPDATE", "SUPERSEDE"} and not isinstance(op.get("record_id"), str):
            msg = f"ops[{i}].record_id is required for {op['op']}"
            raise SchemaError(msg)
    return obj


def validate_spans(raw: str, spans: list[dict]) -> None:
    """Validate P1 deletion spans against the raw text."""
    occupied: list[tuple[int, int]] = []
    for i, span in enumerate(spans):
        span = _dict(span, f"spans[{i}]")
        start, end = span.get("start"), span.get("end")
        text = span.get("text")
        if type(start) is not int or type(end) is not int or start < 0 or end <= start:
            msg = f"spans[{i}] has an invalid range"
            raise SchemaError(msg)
        if end > len(raw) or raw[start:end] != text:
            msg = f"spans[{i}] text does not match raw[{start}:{end}]"
            raise SchemaError(msg)
        for other_start, other_end in occupied:
            if start < other_end and other_start < end:
                msg = f"spans[{i}] overlaps a previous span"
                raise SchemaError(msg)
        occupied.append((start, end))

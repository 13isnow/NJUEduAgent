"""Append-only interaction events with stable IDs and retry idempotency."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from storage import file_lock


class EventError(ValueError):
    """Raised when an event cannot be recorded safely."""


FINAL_TURNS = {"asr_final", "text_final"}
GRADED_EXERCISE = "graded_exercise"
LEARNING_SOURCES = FINAL_TURNS | {GRADED_EXERCISE}
EXERCISE_SUPPORT = {"none", "hint", "example", "diagram", "answer", "unknown"}


@dataclass(frozen=True)
class Event:
    event_id: str
    session_id: str
    turn_id: str
    speaker: str
    text: str
    source: str = "asr_final"
    asr_version: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    context: dict = field(default_factory=dict)
    submission: dict | None = None

    def validate_submission(self) -> None:
        if self.source != GRADED_EXERCISE:
            if self.submission is not None:
                raise EventError("only graded exercises have submission fields")
            return
        sub = self.submission
        if not isinstance(sub, dict) or not all(
            isinstance(s, str) and s.strip() for s in
            (self.session_id, sub.get("submission_id"), sub.get("question_id"), sub.get("question"))
        ):
            raise EventError("a graded exercise needs session, submission and question identifiers and a question")
        if not isinstance(sub.get("answer"), str) or type(sub.get("correct")) is not bool:
            raise EventError("a graded submission needs the answer and a boolean grade")
        if not isinstance(sub.get("support"), str) or sub["support"] not in EXERCISE_SUPPORT:
            raise EventError("expected a known support condition or 'unknown'")
        if self.event_id != _submission_event_id(sub["submission_id"]) or self.turn_id or self.text:
            raise EventError("invalid graded exercise identity")

    @classmethod
    def final_turn(cls, session_id: str, turn_id: str, text: str, *, lesson=None,
                   source="asr_final", recent_turns=(), runtime_events=None) -> Event:
        if not session_id or not turn_id or not isinstance(text, str) or not text.strip():
            raise EventError("a final turn needs a session, turn ID and non-empty text")
        if source not in FINAL_TURNS:
            raise EventError("expected a final speech or text turn")
        context = {"recent_turns": list(recent_turns), "runtime_events": runtime_events or {}}
        if lesson is not None:
            context["lesson"] = lesson
        return cls(stable_event_id(session_id, turn_id), session_id, turn_id, "student", text,
                   source=source, context=context)

    @classmethod
    def graded_exercise(cls, session_id: str, submission_id: str, *, lesson: dict,
                        question_id: str, question: str, answer: str, correct: bool,
                        support: str = "unknown") -> Event:
        submission = {"submission_id": submission_id, "question_id": question_id, "question": question,
                      "answer": answer, "correct": correct, "support": support}
        event_id = _submission_event_id(submission_id)
        return cls(event_id, session_id, "", "student", "", source=GRADED_EXERCISE,
                   context={"lesson": lesson}, submission=submission)

    def as_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "session_id": self.session_id,
            "turn_id": self.turn_id,
            "speaker": self.speaker,
            "text": self.text,
            "source": self.source,
            "asr_version": self.asr_version,
            "created_at": self.created_at,
            "context": self.context,
            **({"submission": self.submission} if self.submission is not None else {}),
        }


def stable_event_id(session_id: str, turn_id: str, attempt: int = 0) -> str:
    """Deterministic ID for retries of the same logical turn input."""
    raw = f"{session_id}\x1f{turn_id}\x1f{attempt}".encode()
    return "ev_" + hashlib.sha256(raw).hexdigest()[:24]


def _submission_event_id(submission_id: str) -> str:
    if not isinstance(submission_id, str) or not submission_id.strip():
        raise EventError("a graded exercise needs a submission ID")
    return "ex_" + hashlib.sha256(submission_id.encode("utf-8")).hexdigest()[:24]


class EventStore:
    """JSONL event log scoped to one experiment group or student directory."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "events.jsonl"
        self._lock = self.root / "events.lock"
        self._offset = 0
        self._receipts: dict[str, tuple[int, bytes]] = {}
        if self.path.exists():
            with file_lock(self._lock), self.path.open("a+b") as handle:
                self._refresh(handle)

    @staticmethod
    def _identity(payload: dict) -> bytes:
        fields = ("session_id", "turn_id", "speaker", "text", "source", "asr_version")
        immutable = [payload.get(key, "asr_final" if key == "source" else None) for key in fields]
        lesson = payload.get("context", {}).get("lesson") or {}
        immutable.extend((lesson.get("lesson_id"), lesson.get("version"), payload.get("submission")))
        return hashlib.sha256(json.dumps(immutable, ensure_ascii=False, sort_keys=True).encode("utf-8")).digest()

    def _recorded(self, event_id: str, identity: bytes) -> bool:
        receipt = self._receipts.get(event_id)
        if receipt is None:
            return False
        if receipt[1] != identity:
            raise EventError(f"conflicting final input for {event_id}")
        return True

    def _refresh(self, handle) -> None:
        """Index only new bytes, including appends made by other processes."""
        handle.seek(self._offset)
        line = handle.readline()
        if not line:
            return
        # A previous writer may have flushed this tail and then failed to fsync.
        # Confirm it is durable before any retry can use a cached receipt for it.
        os.fsync(handle.fileno())
        while line:
            start = self._offset
            if not line.endswith(b"\n"):
                # A final line without a delimiter was never acknowledged by append.
                try:
                    json.loads(line)
                except (ValueError, UnicodeError):
                    handle.truncate(start)
                    handle.seek(start)
                    break
                handle.write(b"\n")  # Accept older complete files without a final LF.
                handle.flush()
            if line.strip():
                payload = json.loads(line)
                self._receipts[payload["event_id"]] = (start, self._identity(payload))
            self._offset = handle.tell()
            line = handle.readline()

    def record_turn(self, session_id: str, turn_id: str, text: str, *,
                    recent_turns=(), runtime_events=None, lesson=None) -> str:
        """Return after the final transcript is on disk. Retries reuse the same turn ID."""
        event = Event.final_turn(session_id, turn_id, text, recent_turns=recent_turns,
                                 runtime_events=runtime_events, lesson=lesson)
        self.append(event)
        return event.event_id

    def append(self, event: Event) -> bool:
        """Append once; return False when the event_id was already recorded."""
        event.validate_submission()
        if not event.event_id or (not event.turn_id and not event.submission):
            msg = "expected an event ID and a turn or submission"
            raise EventError(msg)
        payload = event.as_dict()
        identity = self._identity(payload)
        if self._recorded(event.event_id, identity):
            return False  # Acknowledged journal entries are immutable.
        line = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        with file_lock(self._lock), self.path.open("a+b") as handle:
            self._refresh(handle)
            if self._recorded(event.event_id, identity):
                return False  # Another writer already accepted this turn.
            start = handle.tell()
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
            self._receipts[event.event_id] = (start, identity)
            self._offset = handle.tell()
            return True

    def get(self, event_id: str) -> dict | None:
        with file_lock(self._lock), self.path.open("a+b") as handle:
            self._refresh(handle)
            if event_id not in self._receipts:
                return None
            handle.seek(self._receipts[event_id][0])
            return json.loads(handle.readline())

    def all(self) -> list[dict]:
        with file_lock(self._lock), self.path.open("a+b") as handle:
            self._refresh(handle)
            handle.seek(0)
            return [json.loads(line) for line in handle if line.strip()]

    def __len__(self) -> int:
        with file_lock(self._lock), self.path.open("a+b") as handle:
            self._refresh(handle)
            return len(self._receipts)

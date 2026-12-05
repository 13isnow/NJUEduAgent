"""Student learning memory for a host Deep Agent. Intake needs only the standard library."""

from __future__ import annotations

import ntpath
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING, Callable

from consolidate import consolidate as consolidate_journal
from events import FINAL_TURNS, LEARNING_SOURCES, Event, EventError, EventStore, stable_event_id
from merge import Record

if TYPE_CHECKING:
    from deepagents.backends.protocol import BackendProtocol
    from memory_adapter import StudentBinding


def local_name(value: str) -> str:
    if not isinstance(value, str) or not value or value in {".", ".."}:
        raise ValueError(f"expected a local identifier, received {value!r}")
    reserved = ntpath.isreserved(value) if hasattr(ntpath, "isreserved") else PureWindowsPath(value).is_reserved()
    if reserved or value.endswith((" ", ".")) or any(c in '/\\:<>"|?*' or ord(c) < 32 for c in value):
        raise ValueError(f"expected a local identifier, received {value!r}")
    return value


def _student_dir(parent: Path, student_id: str) -> Path:
    path = parent / local_name(student_id)
    path.mkdir(parents=True, exist_ok=True)
    resolved = path.resolve()
    if resolved.parent != parent.resolve() or resolved.name != student_id:
        raise ValueError(f"ambiguous student directory for {student_id!r}")
    return path


class StudentMemory:
    def __init__(self, root: Path | str, model=None, *,
                 extract_utterance: Callable[[Event, list[Record]], dict] | None = None):
        self.root = Path(root)
        self.model = model
        self._extract_utterance = extract_utterance
        self._journals: dict[str, EventStore] = {}

    def _journal(self, student_id: str) -> EventStore:
        if student_id not in self._journals:
            self._journals[student_id] = EventStore(_student_dir(self.root / "journals", student_id))
        return self._journals[student_id]

    def record(self, student_id: str, event: Event) -> str:
        """Return a durable receipt for a final turn or an independently graded submission."""
        lesson = event.context.get("lesson")
        if not isinstance(lesson, dict) or not all(isinstance(lesson.get(k), str) and lesson[k].strip()
                                                  for k in ("lesson_id", "version")):
            raise EventError("a learning event needs a lesson_id and version")
        if event.speaker != "student" or event.source not in LEARNING_SOURCES:
            raise EventError("expected a final student turn or graded exercise")
        if event.source in FINAL_TURNS and (not event.text.strip() or not event.session_id or not event.turn_id
                                            or event.event_id != stable_event_id(event.session_id, event.turn_id)):
            raise EventError("invalid final turn identity or text")
        self._journal(student_id).append(event)
        return event.event_id

    def consolidate(self, student_id: str) -> list[tuple[dict, list[Record]]]:
        """Process this student's pending events, reusing committed checkpoints on retry."""
        journal = self._journal(student_id)

        def extract(event: Event, records: list[Record]) -> dict:
            from extraction import extract_session

            if self.model is None:
                raise ValueError("a chat model is required to consolidate pending utterances")
            raw = _student_dir(self.root / "raw", student_id)
            return extract_session(self.model, event, records, raw / local_name(event.event_id))

        return consolidate_journal(journal, _student_dir(self.root / "students", student_id),
                                   self._extract_utterance or extract)

    def for_student(self, student_id: str, base_backend: BackendProtocol | None = None) -> StudentBinding:
        """Append binding.middleware to the host list and pass binding.backend to create_deep_agent."""
        from memory_adapter import MEMORY_SOURCE, ReloadingMemoryMiddleware, StudentBinding, build_memory_backend

        directory = _student_dir(self.root / "students", student_id)
        backend = build_memory_backend(directory, base_backend)
        return StudentBinding(backend, ReloadingMemoryMiddleware(backend=backend, sources=[MEMORY_SOURCE]))

"""Apply accepted turns in journal order, separately from transcript intake."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from events import GRADED_EXERCISE, LEARNING_SOURCES, Event, EventStore
from merge import Record, apply_ops
from storage import atomic_write, file_lock
from student_memory import archived_to_markdown, records_to_markdown


def _publish(directory: Path, records: list[Record]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    if any(record.status in {"expired", "superseded"} for record in records):
        atomic_write(directory / "ARCHIVED.md", archived_to_markdown(records))
    atomic_write(directory / "AGENTS.md", records_to_markdown(records))


def consolidate(
    journal: EventStore,
    memory_dir: Path,
    extract: Callable[[Event, list[Record]], dict],
) -> list[tuple[dict, list[Record]]]:
    """Commit each event once; a failed extraction stays pending for the next run.

    Experiment checkpoints also supply the historical snapshots for recall probes.
    The journal and checkpoints stay outside the probe's filesystem.
    """
    with file_lock(journal.root / "consolidate.lock", wait=False):
        events = [item for item in journal.all()
                  if item["speaker"] == "student" and item.get("source", "asr_final") in LEARNING_SOURCES]
        checkpoints = journal.root / "checkpoints"
        checkpoints.mkdir(exist_ok=True)
        records: list[Record] = []
        outcomes = []
        for index, payload in enumerate(events, 1):
            path = checkpoints / f"{index}.json"
            if not path.exists():
                break
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved["session"]["event_id"] != payload["event_id"]:
                raise ValueError(f"checkpoint {index} does not match journal order")
            records = [Record(**item) for item in saved["records"]]
            outcomes.append((saved["session"], records))

        if outcomes:
            # Recover a publication interrupted between the checkpoint and Markdown.
            _publish(memory_dir, records)
        elif (memory_dir / "AGENTS.md").exists():
            raise ValueError("existing memory has no matching checkpoint; choose a new run directory")

        for index in range(len(outcomes), len(events)):
            event = Event(**events[index])
            if event.source == GRADED_EXERCISE:
                event.validate_submission()
                submission = event.submission
                lesson = event.context["lesson"]
                value = {**submission, "source": "observed",
                         "lesson_id": lesson["lesson_id"], "lesson_version": lesson["version"]}
                # Each graded attempt is a distinct observation, even on the same question.
                op = {"op": "ADD", "type": "knowledge", "key": f"exercise:{event.event_id}",
                      "value": value, "confidence": 1.0, "evidence": []}
                session = {"source": GRADED_EXERCISE, "submission_id": submission["submission_id"], "pm": {"ops": [op]}}
            else:
                session = extract(event, records)
                if not session.get("pl") or not session.get("pm"):
                    raise ValueError(f"incomplete learning extraction for {event.event_id}; event remains pending")
            records, diff = apply_ops(records, session["pm"]["ops"], event=event, now=event.created_at)
            session.update(session=index + 1, event_id=event.event_id, session_id=event.session_id, turn_id=event.turn_id,
                           merge_diff=diff, merged_count=len(records))
            saved = {"session": session, "records": [record.as_dict() for record in records]}
            atomic_write(checkpoints / f"{index + 1}.json", json.dumps(saved, ensure_ascii=False))
            _publish(memory_dir, records)
            outcomes.append((session, records))
        return outcomes

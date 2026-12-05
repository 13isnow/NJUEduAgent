"""Extract speech-based learning observations with a host-provided chat model."""

from __future__ import annotations

from pathlib import Path

from events import Event
from schemas import SchemaError, validate_pd, validate_pl, validate_pm, validate_spans


def extract_session(model, event: Event, existing: list, prefix: Path) -> dict:
    """Extract candidates from the captured inputs. Consolidation owns the commit."""
    from runner import apply_p1, build_p1, build_pd, build_pl, build_pm, call_json

    raw = event.text
    session = {**event.context, "text": raw}
    record: dict = {"errors": []}

    p1, raw1, usage1, sec1, err1 = call_json(model, build_p1(session), lambda obj: None)
    record["p1"], record["p1_seconds"], record["p1_tokens"], record["p1_errors"] = p1, sec1, usage1, err1
    prefix.with_name(prefix.name + ".p1.txt").write_text(raw1, encoding="utf-8")
    print(f"  {prefix.name} P1: {'ok' if p1 else 'FAIL'} {sec1}s", flush=True)
    if p1:
        try:
            validate_spans(raw, p1.get("spans", []))
            clean = apply_p1(raw, p1.get("spans", []))
        except SchemaError as exc:
            record["errors"].append(f"P1 spans: {exc}")
            clean = raw
    else:
        clean = raw

    pd, rawd, usaged, secd, errd = call_json(
        model, build_pd(session, clean, p1), validate_pd, text_len=len(raw)
    )
    record["pd"], record["pd_seconds"], record["pd_tokens"], record["pd_errors"] = pd, secd, usaged, errd
    prefix.with_name(prefix.name + ".pd.txt").write_text(rawd, encoding="utf-8")
    print(f"  {prefix.name} P-D: {'ok' if pd else 'FAIL'} {secd}s", flush=True)

    pl, rawl, usagel, secl, errl = call_json(
        model, build_pl(session, clean, pd, p1), validate_pl, text_len=len(raw)
    )
    if pl:
        for entry in pl["report_evidence"]:
            entry["event_id"] = event.event_id
    record["pl"], record["pl_seconds"], record["pl_tokens"], record["pl_errors"] = pl, secl, usagel, errl
    prefix.with_name(prefix.name + ".pl.txt").write_text(rawl, encoding="utf-8")
    print(f"  {prefix.name} P-L: {'ok' if pl else 'FAIL'} {secl}s", flush=True)
    if pl is None:
        return record

    visible = [
        item.as_dict()
        for item in existing
        if item.status == "active" or (item.type == "support" and item.status == "needs_review")
    ]
    pm, rawm, usagem, secm, errm = call_json(
        model, build_pm(pl, visible), validate_pm, text_len=len(raw)
    )
    record["pm"], record["pm_seconds"], record["pm_tokens"], record["pm_errors"] = pm, secm, usagem, errm
    prefix.with_name(prefix.name + ".pm.txt").write_text(rawm, encoding="utf-8")
    print(f"  {prefix.name} P-M: {'ok' if pm else 'FAIL'} {secm}s", flush=True)

    return record

"""Model-backed runner for the P1 / P-D / P-L / P-M development cases.

This is an experiment entry. It does not import or modify the production
harness, Dalton middleware, avatar, speech, or plugin code.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
try:
    from openai import APIError
except ImportError:
    MODEL_API_ERRORS = ()
else:
    MODEL_API_ERRORS = (APIError,)

from case_data import LESSON
from merge import apply_ops
from schemas import SchemaError, validate_pd, validate_pl, validate_pm, validate_spans

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
SYSTEM = "你只输出一个 JSON 对象，不要解释，不要 markdown 代码块，不要输出 JSON 以外的文字。"


def extract_json(text: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.MULTILINE)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        msg = "no JSON object found"
        raise ValueError(msg)
    return json.loads(cleaned[start : end + 1])


def usage_of(response) -> dict:
    usage = getattr(response, "usage_metadata", None) or {}
    return {
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "total_tokens": usage.get("total_tokens"),
    }


def call_json(model, prompt: str, validator, *, text_len: int | None = None, attempts: int = 3):
    """Call the model, parse JSON, and retry on JSON/schema failures."""
    errors: list[str] = []
    total = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    started = time.perf_counter()
    last_raw = ""
    for attempt in range(1, attempts + 1):
        suffix = ""
        if errors:
            suffix = "\n\n上一次输出未通过：\n" + "\n".join(errors[-2:]) + "\n请重新输出严格符合字段要求的 JSON。"
        try:
            response = model.invoke([
                SystemMessage(content=SYSTEM),
                HumanMessage(content=prompt + suffix),
            ])
        except MODEL_API_ERRORS:
            errors.append(f"attempt {attempt}: transient API error")
            time.sleep(2 * attempt)
            continue
        last_raw = response.content if isinstance(response.content, str) else str(response.content)
        usage = usage_of(response)
        for key, value in usage.items():
            if isinstance(value, int):
                total[key] += value
        try:
            payload = extract_json(last_raw)
            if text_len is None:
                validator(payload)
            else:
                validator(payload, text_len=text_len)
            return payload, last_raw, total, round(time.perf_counter() - started, 2), errors
        except (ValueError, SchemaError, json.JSONDecodeError) as exc:
            errors.append(f"attempt {attempt}: {exc}")
    return None, last_raw, total, round(time.perf_counter() - started, 2), errors


def build_p1(case: dict) -> str:
    context = json.dumps(case.get("recent_turns", []), ensure_ascii=False)
    return f"""原文：
{case['text']}

最近话轮：
{context}

活动主题：{case.get('lesson', LESSON).get('activity', '')}

任务：只标注明确不流畅的删除区间，不回答问题，不补字，不改写知识。
保留否定、条件、数量、单位、术语和不确定性。
识别改口的被修正内容、修正标记和修正后内容，另行记录三者关系。
无法安全判断时保留原文。
输出 JSON：
{{"spans":[{{"start":0,"end":0,"type":"filler|repetition|reparandum|interregnum|repair","text":"..."}}],
 "repairs":[{{"reparandum":[0,0],"marker":[0,0],"repair":[0,0]}}],
 "unresolved":[]}}"""


def build_pd(case: dict, clean_text: str, p1: dict | None) -> str:
    runtime = json.dumps(case.get("runtime_events", {}), ensure_ascii=False)
    p1_text = json.dumps(p1, ensure_ascii=False) if p1 else "null"
    return f"""本轮原始转写：
{case['text']}

受约束删除后的文本：
{clean_text}

P1 标注：
{p1_text}

最近话轮：
{json.dumps(case.get('recent_turns', []), ensure_ascii=False)}

运行时事件：
{runtime}

活动主题：{case.get('lesson', LESSON).get('activity', '')}

任务：只整理本轮对话，不回答学生，不写长期记忆，不推断本轮之外的信息。
明确区分学生原话、历史角色说法和数字人自己的解释。
规则：
- current_intent 取改口后的最终意图；不替学生补全没有依据的对象。
- referents 只在证据充分时解析；否则 unresolved=true。
- student_viewpoints 区分 conclusion / reason / hypothesis / uncertainty / report；历史角色转述不等于学生信念。
- repairs 记录 before、after 和类型 correction / supplement / alternative。
- 一次性要求（如“这次先别用公式”）不等于长期偏好；只记录为本轮回答要求。
- dialogue_progress 只记录本轮确实发生的解释、提问、回答和待补解释。
- interaction_state 的 request_repeat / not_heard / confused 只来自明确话语或运行时事件；
  不得根据 playback_completed 推断学生理解。
- playback_completed、answer_stopped 使用运行时事件；模型只填 text_cues。
- evidence 使用原始转写的字符区间，不是清洗后文本的区间。
输出 JSON：
{{"current_intent":{{"question":"","answer_requirements":[""],"scope":""}},
 "referents":[{{"surface":"","resolved":null,"confidence":0.0,"unresolved":false,"evidence":[0,0]}}],
 "student_viewpoints":[{{"claim":"","kind":"conclusion|reason|hypothesis|uncertainty|report",
   "speaker":"student|historical_role","evidence":[0,0]}}],
 "repairs":[{{"before":"","after":"","type":"correction|supplement|alternative","evidence":[0,0]}}],
 "dialogue_progress":{{"explained":[""],"asked":[""],"student_answered":[""],"owed_explanation":[""]}},
 "interaction_state":{{"request_repeat":false,"not_heard":false,"confused":false,
   "answer_stopped":false,"playback_completed":false,"text_cues":[""],"evidence":[0,0]}},
 "unresolved":[""],
 "evidence_refs":[0,0]}}"""


def build_pl(case: dict, clean_text: str, pd: dict | None, p1: dict | None) -> str:
    return f"""课程与活动：
{json.dumps(case.get('lesson', LESSON), ensure_ascii=False)}

本轮原始转写（证据层）：
{case['text']}

P1 受约束删除标注：
{json.dumps(p1, ensure_ascii=False) if p1 else 'null'}

本轮清洗后转录（工作层）：
{clean_text}

P-D 道尔顿单轮整理：
{json.dumps(pd, ensure_ascii=False) if pd else 'null'}

运行时事件：
{json.dumps(case.get('runtime_events', {}), ensure_ascii=False)}

任务：从这次学习会话中提取可长期使用的学生信息，不扮演教师，不回答学生。
规则：
- 区分 self_report（学生自述）、observed（实际表现）、inferred（系统推断）。
- AI 讲解、播放完成、学生说“懂了”、提示后答对，都不等于独立掌握。
- 历史角色说法、学生转述和学生自己的判断分开。
- 旧记忆只用于比较；新记录不能因时间更晚就覆盖旧结论。
- 证据不足时写 needs_review，不编造掌握度、人格或敏感信息。
- 同一目标下不同帮助条件的表现分别记录。
- 一次性要求（如“这次先别用公式”“这次讲个例子”）只在 support_effects 里标 duration=one_off，
  不写成长期偏好；只有跨会话重复或明确长期表达才标 recurring。
- 每条知识/误解/成长结论必须有 evidence；evidence 使用原始转写的字符区间。
- 改口前的错误说法也是证据：可以记录为 misconception 或 trajectory，不要因为清洗后文本没有就丢掉。
输出 JSON：
{{"goals_background":{{"learning_goal":"","prerequisites":[""],"self_declared_needs":[""]}},
 "history_progress":{{"lessons":[{{"lesson_id":"","version":"","status":"completed|in_progress|not_started","evidence":[0,0]}}],
   "completed_activities":[""],"pending":[""]}},
 "knowledge_ability":[{{"concept":"","level":"recall|explain|apply|transfer|reason_with_evidence",
   "performance":"","support":"none|hint|example|diagram|answer",
   "source":"self_report|observed|inferred","confidence":0.0,"evidence":[0,0]}}],
 "misconceptions":[{{"misconception":"","reasoning_break":"","confused_with":[""],
   "context":"","status":"active|corrected|needs_review","evidence":[0,0]}}],
 "support_effects":[{{"support_type":"hint|example|diagram|pace|modality","effect":"",
   "student_preference":"","duration":"one_off|recurring|unknown","evidence":[0,0]}}],
 "growth_followups":{{"corrections":[{{"from":"","to":"","evidence":[0,0]}}],
   "breakthroughs":[{{"what":"","independent":false,"evidence":[0,0]}}],
   "unresolved":[""],"unverified":[""]}},
 "current_state":[{{"goal":"","performance":"","progress":"","difficulty":"","uncertainty":""}}],
 "trajectory":[{{"before":"","after":"","reason":"","evidence":[0,0]}}],
 "report_evidence":[{{"event_id":"","task":"","student_said_or_did":"","help_received":"","evidence":[0,0]}}],
 "needs_review":[""]}}"""


def build_pm(pl: dict | None, existing: list) -> str:
    active = [item for item in existing if item.get("status") == "active"]
    pending = [
        item for item in existing
        if item.get("status") == "needs_review" and item.get("type") == "support"
    ]
    return f"""已有有效记忆：
{json.dumps(active, ensure_ascii=False)}

待确认的一次性支持卡（此前会话提出、尚未获得重复证据）：
{json.dumps(pending, ensure_ascii=False)}

P-L 候选：
{json.dumps(pl, ensure_ascii=False) if pl else 'null'}

任务：更新学生记忆库。只输出操作，不解释，不删除原始证据。
规则：
- teacher 纠正优先级最高；其次是更新、置信度更高、证据更充分的记录。
- 同一事实复述用 UPDATE；明确改口用 SUPERSEDE，旧记录保留。
- 同一 key 的更新必须用 UPDATE/SUPERSEDE 并带已有 record_id，不得重复 ADD。
- 与已有记忆语义相同的事实，即使 key 措辞不同，也必须 UPDATE/SUPERSEDE 对应记录，
  不得新增 ADD；只有记忆里没有的新事实才用 ADD。
- UPDATE/SUPERSEDE 的 record_id 必须原样复制已有有效记忆里的 record_id，不得编造。
- misconception 被纠正时，UPDATE 的 value.status 必须写 corrected，不能只改描述。
- 不同帮助条件、不同任务难度下的表现分开记录。
- duration=one_off 的一次性支持请求只能写成 needs_review，不能成为 active 偏好；
  跨会话重复或明确长期表达才可写为 active support。
- duration=recurring 的记录是长期事实：不要写 status=needs_review，直接 active。
- support 记录按主题归并，同一主题只允许一张卡：
  * 已有记忆里存在同主题 support 记录（key 措辞可以不同），本轮该请求再次出现时，
    UPDATE 该记录（用已有 record_id），value.duration 写 recurring，不得 ADD 新卡；
  * 首次出现且无长期信号时 ADD，value.duration 写 one_off、status 写 needs_review。
  示例：已有 [support | key=no_formula | {{"duration":"one_off"}}]，本轮学生又说"还是别用公式"
  → UPDATE 该 record_id，value 写 {{"duration":"recurring","student_preference":"避免公式讲解"}}。
  "再次出现"指学生本轮主动再次提出同一请求；仅提及或正面评价过去的使用
  （如"上次那个例子不错"）不构成重复偏好，不得据此升级。
- 待确认支持卡必须逐张对照本轮 P-L 候选：只有当本轮学生再次主动提出同一请求
  （如"还是画图吧""还是先别用公式"）或明确长期表达（如"以后都…"），才 UPDATE 该卡
  升级为 recurring（即使原卡 status 是 needs_review 也要 UPDATE）；
  仅提及或正面评价过去的使用（如"上次那个例子不错"）不构成重复偏好，保持不动。
  本轮没有再次出现的待确认卡保持不动，不因时间更晚就改写或删除。
- 证据不足或状态未验证的记录写 status=needs_review，不要写成 active。
- 冲突无法裁决时保留双方并标 needs_review。
- 同一 key 的有效记录数量设上限；超出时合并证据，不丢来源。
- 不得编造证据；没有 evidence 的候选不写入。
- op.evidence 只引用本轮 P-L 候选的 evidence 区间，不复制已有记忆里的旧 evidence。
输出 JSON：
{{"ops":[{{"op":"ADD|UPDATE|SUPERSEDE|NOOP","record_id":null,
 "type":"profile|progress|knowledge|misconception|support|growth|state",
 "key":"","value":{{}},"confidence":0.0,"evidence":[0,0],"reason":""}}]}}"""


def apply_p1(raw: str, spans: list[dict]) -> str:
    ordered = sorted(spans, key=lambda item: item["start"], reverse=True)
    text = raw
    for span in ordered:
        text = text[: span["start"]] + text[span["end"] :]
    return text


def case_checks(case: dict, pd: dict | None, pl: dict | None, pm: dict | None) -> dict:
    checks: dict[str, bool | str] = {}
    if case["case_id"] == "repair-02" and pd:
        checks["intent_mentions_rutherford"] = "卢瑟福" in json.dumps(pd["current_intent"], ensure_ascii=False)
    if case["case_id"] == "interaction-01" and pd:
        state = pd["interaction_state"]
        checks["final_confused"] = bool(state["confused"])
        checks["not_confused_as_not_heard"] = not bool(state["not_heard"])
    if case["case_id"] == "referent-01" and pd:
        checks["referent_correct_or_conservative"] = any(
            "卢瑟福" in str(item.get("resolved"))
            or item.get("unresolved")
            or not item.get("resolved")
            for item in pd["referents"]
        )
    if case["case_id"] == "misconception-01" and pl:
        checks["misconception_kept_or_needs_review"] = bool(
            pl["misconceptions"] or pl["needs_review"]
        )
    if case["case_id"] == "oneoff-01" and pl:
        text = json.dumps(pl["support_effects"], ensure_ascii=False)
        checks["oneoff_not_long_term_preference"] = "这次" not in text
        if pm:
            bad = []
            for op in pm.get("ops", []):
                if op.get("type") != "support" or op.get("op") == "NOOP":
                    continue
                value = op.get("value") or {}
                text = json.dumps(value, ensure_ascii=False)
                one_off = "本轮" in text or "这次" in text
                marked = value.get("duration") == "one_off" or value.get("status") == "needs_review"
                if one_off and not marked:
                    bad.append(op)
            checks["oneoff_not_active_preference"] = not bad
    return checks


def main() -> None:
    from langchain_openai import ChatOpenAI
    from njueagent.env import load_local_env
    from njueagent.openai_compat import resolve_chat_model

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=HERE / "cases" / "dev_cases.jsonl")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--max-cases", type=int, default=None)
    args = parser.parse_args()

    load_local_env(ROOT / ".env")
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
    configured = (os.environ.get("OPENAI_MODEL", "").strip()
                  or os.environ.get("BASE_MODEL", "").strip()
                  or os.environ.get("base_model", "").strip())
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is missing")
    model_name = resolve_chat_model(api_key, base_url, configured)
    timeout = float(os.environ.get("OPENAI_TIMEOUT_SECONDS", "120"))
    model = ChatOpenAI(
        model=model_name,
        api_key=api_key,
        base_url=base_url,
        use_responses_api=False,
        max_tokens=1800,
        timeout=timeout,
        max_retries=1,
    )

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_dir = args.out or (Path("D:/TAS/runtime/tas_memory_speech") / stamp)
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(exist_ok=True)

    cases = []
    for line in args.cases.read_text(encoding="utf-8").splitlines():
        if line.strip():
            cases.append(json.loads(line))
    if args.max_cases:
        cases = cases[: args.max_cases]

    print(f"model: {model_name}")
    print(f"cases: {len(cases)}")
    print(f"out: {out_dir}")

    results = []
    for case in cases:
        case_id = case["case_id"]
        print(f"\n=== {case_id} ({case['family']}) ===", flush=True)
        record: dict = {"case_id": case_id, "family": case["family"], "errors": []}

        p1, raw1, usage1, sec1, err1 = call_json(model, build_p1(case), lambda obj: None)
        record["p1"] = p1
        record["p1_seconds"] = sec1
        record["p1_tokens"] = usage1
        record["p1_errors"] = err1
        (raw_dir / f"{case_id}.p1.txt").write_text(raw1, encoding="utf-8")
        print(f"  P1: {'ok' if p1 else 'FAIL'} {sec1}s", flush=True)
        if p1:
            try:
                validate_spans(case["text"], p1.get("spans", []))
                clean_text = apply_p1(case["text"], p1.get("spans", []))
            except SchemaError as exc:
                record["errors"].append(f"P1 spans: {exc}")
                clean_text = case["text"]
        else:
            clean_text = case["text"]

        pd, rawd, usaged, secd, errd = call_json(
            model, build_pd(case, clean_text, p1), validate_pd, text_len=len(case["text"])
        )
        record["pd"] = pd
        record["pd_seconds"] = secd
        record["pd_tokens"] = usaged
        record["pd_errors"] = errd
        (raw_dir / f"{case_id}.pd.txt").write_text(rawd, encoding="utf-8")
        print(f"  P-D: {'ok' if pd else 'FAIL'} {secd}s", flush=True)

        pl, rawl, usagel, secl, errl = call_json(
            model, build_pl(case, clean_text, pd, p1), validate_pl, text_len=len(case["text"])
        )
        record["pl"] = pl
        record["pl_seconds"] = secl
        record["pl_tokens"] = usagel
        record["pl_errors"] = errl
        (raw_dir / f"{case_id}.pl.txt").write_text(rawl, encoding="utf-8")
        print(f"  P-L: {'ok' if pl else 'FAIL'} {secl}s", flush=True)

        pm, rawm, usagem, secm, errm = call_json(
            model, build_pm(pl, []), validate_pm, text_len=len(case["text"])
        )
        record["pm"] = pm
        record["pm_seconds"] = secm
        record["pm_tokens"] = usagem
        record["pm_errors"] = errm
        (raw_dir / f"{case_id}.pm.txt").write_text(rawm, encoding="utf-8")
        print(f"  P-M: {'ok' if pm else 'FAIL'} {secm}s", flush=True)

        merged = []
        if pm:
            try:
                merged_records, diff = apply_ops([], pm["ops"])
                merged = [item.as_dict() for item in merged_records]
                record["merge_diff"] = diff
            except Exception as exc:  # noqa: BLE001 - experiment record
                record["errors"].append(f"merge: {exc}")
        record["merged_records"] = merged
        record["checks"] = case_checks(case, pd, pl, pm)
        results.append(record)

        with (out_dir / "results.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    summary = {
        "model": model_name,
        "cases": len(results),
        "p1_ok": sum(1 for item in results if item.get("p1")),
        "pd_ok": sum(1 for item in results if item.get("pd")),
        "pl_ok": sum(1 for item in results if item.get("pl")),
        "pm_ok": sum(1 for item in results if item.get("pm")),
        "total_tokens": sum(
            (item.get(key) or {}).get("total_tokens") or 0
            for item in results
            for key in ("p1_tokens", "pd_tokens", "pl_tokens", "pm_tokens")
        ),
        "seconds": round(sum(
            (item.get(key) or 0)
            for item in results
            for key in ("p1_seconds", "pd_seconds", "pl_seconds", "pm_seconds")
        ), 1),
        "checks": {item["case_id"]: item.get("checks", {}) for item in results},
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n" + json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\nresults: {out_dir / 'results.jsonl'}")


if __name__ == "__main__":
    main()

"""Frozen lesson and multi-session fixtures, available without a model SDK."""

import json
from pathlib import Path

LESSON = {
    "lesson_id": "dev-chem-history-01",
    "version": "v1",
    "activity": "比较道尔顿原子论与卢瑟福核式模型",
    "goal": "能说出两者对原子结构的不同主张，并能区分历史角色说法与学生自己的判断",
    "evaluation": "能复述主张、能用自己的话解释差异、能在提示后或独立完成",
}


def multi_cases(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    decoder = json.JSONDecoder()
    cases = []
    pos = 0
    while pos < len(text):
        if text[pos].isspace():
            pos += 1
            continue
        case, pos = decoder.raw_decode(text, pos)
        cases.append(case)
    return cases

"""Deterministic near-duplicate guard for support records.

Inspired by DS-Bot's readdMatch: token overlap on CJK bigrams with a
containment threshold. Only fires on near-verbatim repeats; semantic repeats
with different wording are left to the model (P-M sees pending support cards
and is told to merge them).

Negation protection: a preference stated with a negation ("别用公式") is not
a near-duplicate of one without it ("用公式").
"""

from __future__ import annotations

import re

HAN = re.compile(r"[\u4e00-\u9fff]+")
NEG_CHARS = set("不别没非无免")

STOPWORDS = {
    "本轮", "本次", "这次", "使用", "采用", "希望", "倾向", "学生", "自述",
    "觉得", "认为", "讲解", "呈现", "方式", "请求", "观察", "尚未", "实际",
    "学习", "表现", "后续", "尽量", "还是", "比较", "说明", "区分", "内容",
    "信息", "主题", "相关", "更好", "容易", "明白", "可以", "是否",
}

THRESHOLD = 0.8


def words_of(text: str) -> set[str]:
    words: set[str] = set()
    for run in HAN.findall(text):
        for i in range(len(run) - 1):
            bigram = run[i : i + 2]
            if bigram not in STOPWORDS:
                words.add(bigram)
    return words


def value_text(value) -> str:
    if isinstance(value, dict):
        return " ".join(str(item) for item in value.values() if isinstance(item, str))
    if isinstance(value, list):
        return " ".join(str(item) for item in value)
    return str(value)


def _has_negation(text: str) -> bool:
    return any(char in NEG_CHARS for char in "".join(HAN.findall(text)))


def near_dup(a: str, b: str) -> bool:
    if _has_negation(a) != _has_negation(b):
        return False
    words_a, words_b = words_of(a), words_of(b)
    if not words_a or not words_b:
        return False
    overlap = len(words_a & words_b) / min(len(words_a), len(words_b))
    return overlap >= THRESHOLD

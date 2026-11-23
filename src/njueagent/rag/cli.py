"""CLI for course questions that must be supported by published evidence."""

from __future__ import annotations

import argparse
import math
import os
from functools import cache
from pathlib import Path

from langchain_openai import ChatOpenAI
from openai import APIError

from njueagent.env import load_local_env
from njueagent.openai_compat import resolve_chat_model
from .client import RagFlowClient
from .config import RagConfigError, RagSettings
from .qa import GenerationError, answer_from_course

ROOT = Path(__file__).resolve().parents[3]


def build_model() -> ChatOpenAI:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        raise GenerationError("缺少 OPENAI_API_KEY")
    url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
    name = next((value for var in ("OPENAI_MODEL", "BASE_MODEL", "base_model")
                 if (value := os.getenv(var, "").strip())), "")
    timeout = float(os.getenv("OPENAI_TIMEOUT_SECONDS", "90"))
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("OPENAI_TIMEOUT_SECONDS 必须是正数")
    return ChatOpenAI(
        model=resolve_chat_model(key, url, name), api_key=key, base_url=url,
        use_responses_api=False, max_tokens=1800, timeout=timeout, max_retries=1,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="依据已发布课程资料回答问题并列出出处。")
    parser.add_argument("--prompt", help="回答一个课程问题后退出")
    args = parser.parse_args(argv)
    load_local_env(ROOT / ".env")
    get_model = cache(build_model)

    def generate(messages):
        try:
            return get_model().invoke(messages).text
        except (APIError, OSError, RuntimeError, ValueError) as exc:
            raise GenerationError from exc

    def ask(prompt: str) -> int:
        parts = prompt.strip().split(maxsplit=1)
        question = prompt.strip()
        if parts and parts[0] == "/rag":
            question = parts[1] if len(parts) == 2 else ""
        if not question:
            print("用法：直接输入课程问题，或输入 /rag <课程问题>")
            return 2
        try:
            settings = RagSettings.load(ROOT)
        except RagConfigError as exc:
            print(f"课程配置不可用：{exc}")
            return 1
        answer = answer_from_course(question, settings.release, RagFlowClient(settings), generate)
        print(f"\nAI > {answer}")
        return 0

    if args.prompt is not None:
        return ask(args.prompt)
    print("课程问答：直接输入问题（也可用 /rag）；每次独立检索；/quit 退出。")
    while True:
        try:
            prompt = input("\n你 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if prompt in {"/quit", "quit", "exit"}:
            return 0
        if prompt:
            ask(prompt)

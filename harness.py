"""Central interactive Deep Agents harness with local plugin discovery."""

from __future__ import annotations

import argparse
import atexit
import json
import os
import sys
from pathlib import Path
from uuid import uuid4

from deepagents import create_deep_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from openai import APIError

from njueagent.env import load_local_env
from njueagent.openai_compat import resolve_chat_model
from njueagent.plugins import discover_plugins

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT


def build_agent():
    """Build one agent from shared configuration and discovered plugins."""
    load_local_env(ROOT / ".env")
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
    if not api_key:
        msg = f"OPENAI_API_KEY is missing from {ROOT / '.env'}"
        raise RuntimeError(msg)
    contributions = discover_plugins(WORKSPACE)
    for contribution in contributions:
        for callback in contribution.shutdown:
            atexit.register(callback)
    configured_model = (
        os.environ.get("OPENAI_MODEL", "").strip()
        or os.environ.get("BASE_MODEL", "").strip()
        or os.environ.get("base_model", "").strip()
    )
    model = ChatOpenAI(
        model=resolve_chat_model(api_key, base_url, configured_model),
        api_key=api_key,
        base_url=base_url,
        use_responses_api=False,
        max_tokens=1800,
        timeout=90,
        max_retries=1,
    )
    prompt_parts = [
        "你是化学史学习助手。需要可视化时优先调用已注册的领域工具，不要现场生成可视化代码。",
        *(item.system_prompt for item in contributions if item.system_prompt),
    ]
    tools = [tool for item in contributions for tool in item.tools]
    agent = create_deep_agent(
        model=model,
        tools=tools,
        checkpointer=InMemorySaver(),
        system_prompt="\n\n".join(prompt_parts),
    )
    return agent, tuple(item.name for item in contributions)


def message_text(message: AIMessage | ToolMessage) -> str:
    """Extract visible text from a LangChain message."""
    if isinstance(message.content, str):
        return message.content
    return "\n".join(
        block.get("text", "")
        for block in message.content
        if isinstance(block, dict) and block.get("type") == "text"
    )


def run_turn(agent, config: dict, prompt: str) -> bool:
    """Run one turn and print viewer URLs plus the final response."""
    try:
        result = agent.invoke({"messages": [{"role": "user", "content": prompt}]}, config)
    except APIError as error:
        print(f"\n[模型请求失败] {error}")
        return False
    turn_messages = []
    for message in reversed(result["messages"]):
        if isinstance(message, HumanMessage):
            break
        turn_messages.append(message)
    turn_messages.reverse()
    for message in turn_messages:
        if not isinstance(message, ToolMessage):
            continue
        try:
            viewer_url = json.loads(message_text(message))["viewer"]["url"]
            print(f"\n[模型地址] {viewer_url}")
        except (KeyError, TypeError, json.JSONDecodeError):
            continue
    final = next(
        (
            message
            for message in reversed(turn_messages)
            if isinstance(message, AIMessage) and message_text(message)
        ),
        None,
    )
    if final is not None:
        print(f"\nAI > {message_text(final)}")
    return True


def main() -> None:
    """Run one request or an interactive multi-plugin conversation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", help="Run one request and keep viewers alive")
    args = parser.parse_args()
    agent, plugin_names = build_agent()
    print(f"已加载插件：{', '.join(plugin_names) if plugin_names else '无'}")
    config = {"configurable": {"thread_id": uuid4().hex}, "recursion_limit": 30}
    if args.prompt:
        if run_turn(agent, config, args.prompt):
            input("\n查看器正在运行，按 Enter 结束。")
        return
    print("输入自然语言请求；/new 新建会话；/quit 退出。")
    while True:
        prompt = input("\n你 > ").strip()
        if prompt in {"/quit", "quit", "exit"}:
            return
        if prompt == "/new":
            config["configurable"]["thread_id"] = uuid4().hex
            print("已开始新会话。")
        elif prompt:
            run_turn(agent, config, prompt)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()

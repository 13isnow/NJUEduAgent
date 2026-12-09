"""Central interactive Deep Agents harness with local plugin discovery."""

from __future__ import annotations

import argparse
import atexit
import json
import os
import sys
from pathlib import Path
from uuid import uuid4
import asyncio

from deepagents import create_deep_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from openai import APIError

from njueagent.env import load_local_env
from njueagent.openai_compat import resolve_chat_model
from njueagent.plugins import discover_plugins
from njueagent.speech import InteractiveChat, SoundDeviceAudio, InteractiveChatCfg



ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT
RECORD_FILE = ROOT / "recording.wav" 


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



class Model:
    def __init__(self):
        self.agent, plugin_names = build_agent()
        print(f"已加载插件：{', '.join(plugin_names) if plugin_names else '无'}")
        self.config = {"configurable": {"thread_id": uuid4().hex}, "recursion_limit": 30}


    async def reply(self, text: str) -> str:
        agent = self.agent
        config = self.config
        """Run one turn and print viewer URLs plus the final response."""
        try:
            result = await agent.ainvoke({"messages": [{"role": "user", "content": text}]}, self.config)
        except APIError as error:
            print(f"\n[模型请求失败] {error}")
            return ""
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
        return message_text(final) if final is not None else ""

async def main(cfg: InteractiveChatCfg) -> None:
    model = Model()
    chat = InteractiveChat.from_config(model=model, cfg=cfg)
    with SoundDeviceAudio(cfg.audio_io_cfg) as audio:
        print("Microphone on (echo test). Wear headphones; Ctrl+C to exit.", flush=True)
        await chat.run(audio, spk_name=cfg.tts_cfg.spk_name)

if __name__ == "__main__":
    asyncio.run(main(InteractiveChatCfg.from_cli()))

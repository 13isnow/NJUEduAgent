"""Chinese-only Dalton conversations using the Deep Agents harness."""

from __future__ import annotations

import argparse
import math
import os
from pathlib import Path
from uuid import uuid4

from deepagents import create_deep_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from openai import APIError

from njueagent.env import load_local_env
from njueagent.console import configure_console, normalize_prompt
from njueagent.openai_compat import resolve_chat_model
from njueagent.dalton import (
    DALTON_SYSTEM_PROMPT, DaltonMiddleware, DaltonOutputFilter, checked_reply,
    fallback_for_question, visible_text,
)

from njueagent.speech import TTSService, STTService
from njueagent.speech.STT.cli import recognize
from njueagent.speech.STT.protocol import ASRError


ROOT = Path(__file__).resolve().parent


def build_agent():
    """Build Dalton without exposing tools or instructions from later periods."""
    load_local_env(ROOT / ".env")
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
    if not api_key:
        msg = f"OPENAI_API_KEY is missing from {ROOT / '.env'}"
        raise RuntimeError(msg)
    configured_model = (
        os.environ.get("OPENAI_MODEL", "").strip()
        or os.environ.get("BASE_MODEL", "").strip()
        or os.environ.get("base_model", "").strip()
    )
    provider = os.environ.get('CHAT_PROVIDER', 'openai').strip().lower()
    if provider not in {'openai', 'ollama'}:
        raise ValueError('CHAT_PROVIDER must be openai or ollama')
    request_timeout = float(os.environ.get('OPENAI_TIMEOUT_SECONDS', '90'))
    if not math.isfinite(request_timeout) or request_timeout <= 0:
        raise ValueError('OPENAI_TIMEOUT_SECONDS must be a positive finite number')
    model_options = {}
    if provider == 'ollama':
        # Supported by Ollama's OpenAI-compatible chat endpoint. Keep the model
        # and its prompt cache available between questions instead of unloading
        # after the default five idle minutes. Other providers get no extension.
        model_options['extra_body'] = {'keep_alive': os.environ.get('OLLAMA_KEEP_ALIVE', '30m')}
    model = ChatOpenAI(
        model=resolve_chat_model(api_key, base_url, configured_model),
        api_key=api_key,
        base_url=base_url,
        use_responses_api=False,
        max_tokens=1800,
        timeout=request_timeout,
        max_retries=1,
        **model_options,
    )
    agent = create_deep_agent(
        model=model,
        tools=[],
        middleware=[DaltonMiddleware()],
        checkpointer=InMemorySaver(),
        system_prompt=DALTON_SYSTEM_PROMPT,
    )
    return agent, ()


def message_text(message: AIMessage | ToolMessage) -> str:
    """Extract visible text from a LangChain message."""
    return visible_text(message)



def run_turn(agent, config: dict, prompt: str, tts_service: TTSService | None=None, stream: bool = False) -> bool:
    """Run one turn and use the same checked Chinese reply for text and speech."""
    try:
        prompt = normalize_prompt(prompt)
    except UnicodeError:
        print("\n[输入编码错误] 问题包含无法解码的字符，请重新输入或粘贴。")
        return False
    if stream and tts_service is not None:
        return run_streaming_turn(agent, config, prompt, tts_service)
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
    final = next(
        (
            message
            for message in reversed(turn_messages)
            if isinstance(message, AIMessage) and message_text(message)
        ),
        None,
    )
    if final is not None:
        text = checked_reply(message_text(final), fallback_for_question(prompt))
        print(f"\n道尔顿 > {text}")
        if tts_service is not None:
            tts_service.synthesize(text, output_file=None)
    return True


def run_streaming_turn(agent, config: dict, prompt: str, tts_service: TTSService) -> bool:
    """Stream root-agent text into a serial TTS worker while it is generated."""
    speech = tts_service.start_stream()
    events = None
    streamed_model_text = False
    output_filter = DaltonOutputFilter(
        chunk_chars=getattr(getattr(tts_service, 'tts', None), 'first_chunk_chars', 32) or 32,
        fallback=fallback_for_question(prompt),
    )
    def emit(text):
        if text:
            print(text, end='', flush=True)
            speech.feed(text)
    try:
        print('\n道尔顿 > ', end='', flush=True)
        events = agent.stream(
            {'messages': [{'role': 'user', 'content': prompt}]}, config,
            stream_mode=['messages', 'updates'], subgraphs=False,
        )
        for mode, data in events:
            if mode == 'messages':
                chunk, metadata = data
                if metadata.get('langgraph_node') != 'model' or not isinstance(chunk, AIMessage):
                    continue
                if getattr(chunk, 'tool_call_chunks', None) or chunk.tool_calls:
                    continue
                text = message_text(chunk)
                if text:
                    streamed_model_text = True
                    speech.mark_text_received()
                    emit(output_filter.feed(text))
            elif mode == 'updates':
                for node, update in data.items():
                    if not isinstance(update, dict):
                        continue
                    for message in update.get('messages', []):
                        if node == 'model' and isinstance(message, AIMessage):
                            # Providers that return a whole message still work;
                            # never speak it twice if chunks were already seen.
                            if not streamed_model_text and not message.tool_calls:
                                text = message_text(message)
                                speech.mark_text_received()
                                emit(output_filter.feed(text))
                    if node == 'model':
                        emit(output_filter.flush())
                        speech.flush_text()
                        streamed_model_text = False
        emit(output_filter.flush())
        print(flush=True)
        speech.finish()
        metrics = speech.metrics
        if metrics.get('samples', 0):
            print(f"[流式语音] 模型首字 {metrics['first_text_seconds']:.2f} 秒；"
                  f"文字缓冲 {metrics['text_buffer_seconds']:.2f} 秒；"
                  f"TTS 首包 {metrics['tts_first_chunk_seconds']:.2f} 秒。")
            if 'first_playback_seconds' in metrics:
                print(f"[开始播放] 提问后 {metrics['first_playback_seconds']:.2f} 秒；"
                      f"音频总长 {metrics['audio_seconds']:.1f} 秒。")
            else:
                print(f"[首段音频] 提问后 {metrics['first_audio_seconds']:.2f} 秒；"
                      f"音频总长 {metrics['audio_seconds']:.1f} 秒。")
        return True
    except KeyboardInterrupt:
        speech.cancel()
        print('\n[已停止] 本轮生成和朗读已中断，可以继续提问。')
        return False
    except Exception as error:
        speech.cancel()
        print(f'\n[流式回答失败] {error}')
        return False
    finally:
        if events is not None and hasattr(events, 'close'):
            events.close()


def main() -> None:
    """Run one request or an interactive Dalton conversation."""
    configure_console()
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--prompt", help="Run one request (with --stt, legacy WAV file path)")
    inputs.add_argument("--audio-file", help="Recognize a 16 kHz mono PCM16 WAV; requires --stt")
    parser.add_argument("--stt", action="store_true", default=False, help="Enable speech-to-text for user input")
    parser.add_argument("--tts", action="store_true", default=False, help="Enable text-to-speech for AI responses")
    parser.add_argument("--tts-stream", action=argparse.BooleanOptionalAction, default=None,
                        help="Stream model text, synthesis and playback (default when --tts is enabled)")
    args, _ = parser.parse_known_args()
    if args.tts_stream and not args.tts:
        parser.error('--tts-stream requires --tts')
    if args.audio_file and not args.stt:
        parser.error('--audio-file requires --stt')
    agent, _ = build_agent()
    print('已进入道尔顿对话。')
    config = {"configurable": {"thread_id": uuid4().hex}, "recursion_limit": 30}

    tts_service = TTSService(parser) if args.tts else None
    try:
        stt_service = STTService(parser) if args.stt else None
    except ASRError as error:
        print(f'[语音配置错误] {error}')
        return
    args = parser.parse_args()
    if args.tts_stream is None:
        args.tts_stream = args.tts


    if args.prompt or args.audio_file:
        text = recognize(stt_service, args.audio_file or args.prompt) if stt_service else args.prompt
        if text and run_turn(agent, config, text, tts_service, args.tts_stream):
            input("\n本轮对话结束，按 Enter 退出。")
        return
    print("输入自然语言请求；/new 新建会话；/quit 退出。")
    if stt_service is not None:
        print('输入 /speak 开始语音提问，按 Enter 结束录音并发送。')
    while True:
        try:
            prompt = input("\n你 > ").strip()
        except UnicodeError:
            print("\n[输入编码错误] 请重新输入或粘贴问题。")
            continue
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if prompt in {"/quit", "quit", "exit"}:
            return
        if prompt == "/new":
            config["configurable"]["thread_id"] = uuid4().hex
            print("已开始新会话。")
        elif prompt == "/speak":
            if stt_service is None:
                print("请添加 --stt 启动参数以开启语音输入。")
                continue
            text = recognize(stt_service)
            if text:
                run_turn(agent, config, text, tts_service, args.tts_stream)
        elif prompt:
            run_turn(agent, config, prompt, tts_service, args.tts_stream)


if __name__ == "__main__":
    main()

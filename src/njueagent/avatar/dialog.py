"""Bounded browser microphone input and one serialized conversation at a time."""

import asyncio
from dataclasses import dataclass
from queue import Queue
from threading import Event, Lock
from uuid import uuid4

from .config import AvatarError
from njueagent.speech.STT.protocol import ASRError

INTRODUCTION = "同学们好，我是约翰·道尔顿，很高兴和大家一起交流！"


@dataclass(frozen=True)
class Introduction:
    text: str = INTRODUCTION


class BrowserDialog:
    def __init__(self, stt=None, voice_error=None):
        self.stt = stt
        self.voice_error = voice_error
        self.prompts = Queue(maxsize=1)
        self.cancelled = Event()
        self.ended = Event()
        self.lock = Lock()
        self.speech = None
        self.phase = "preparing"
        self.question = self.answer = self.partial = self.error = ""
        self.voice_id = None
        self.voice_task = None
        self.audio = None
        self.sequence = self.received = 0
        self.mode = "manual"
        self.introduced = False
        self.activity = 0

    def snapshot(self):
        with self.lock:
            return {"phase": self.phase, "question": self.question, "answer": self.answer,
                    "partial": self.partial, "error": self.error, "voiceEnabled": bool(self.stt),
                    "voiceError": self.voice_error, "maxSeconds": self.stt.max_seconds if self.stt else 60,
                    "mode": self.mode, "activity": self.activity}

    def ready(self):
        with self.lock:
            self.phase = "idle"
            self._introduce()

    def _introduce(self):
        """Called while holding the lock; enqueue once, without prompting the LLM."""
        if self.mode == "continuous" and not self.introduced:
            self.introduced = True
            self.cancelled.clear()
            self.phase = "greeting"
            self.activity += 1
            self.prompts.put_nowait(Introduction())

    def submit(self, text, *, voice=False):
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= 2000:
            raise AvatarError("请输入 1 到 2000 字的问题。")
        with self.lock:
            expected = "transcribing" if voice else "idle"
            if self.phase != expected or self.ended.is_set():
                raise AvatarError("请等待本轮结束，或先停止当前回答。")
            self.cancelled.clear()
            self.question, self.answer, self.error = text.strip(), "", ""
            self.phase = "answering"
            if not voice:
                self.activity += 1
            self.prompts.put_nowait(self.question)

    def bind_speech(self, speech):
        with self.lock:
            self.speech = speech
        if self.cancelled.is_set():
            speech.cancel()

    def append_answer(self, text):
        with self.lock:
            self.answer += text

    def finish_turn(self, success):
        with self.lock:
            self.speech = None
            self.phase = "idle"
            if not success and not self.cancelled.is_set():
                self.error = "本轮回答未完成，请重试。"

    def cancel_answer(self):
        self.cancelled.set()
        with self.lock:
            speech = self.speech
            if self.phase in ("answering", "greeting"):
                self.phase = "stopping"
        if speech:
            speech.cancel()

    async def action(self, action, data):
        if self.ended.is_set():
            raise AvatarError("会话已结束。")
        if action == "mode":
            mode = data.get("mode")
            if mode not in ("manual", "continuous"):
                raise AvatarError("请选择手动对话或连续对话。")
            if mode == "continuous" and not self.stt:
                raise AvatarError(self.voice_error or "连续对话需要配置语音识别。")
            with self.lock:
                if self.phase not in ("idle", "preparing"):
                    raise AvatarError("请等当前回答结束后切换模式。")
                self.mode, self.error = mode, ""
                if self.phase == "idle":
                    self._introduce()
        elif action == "text":
            self.submit(data.get("text"))
        elif action == "voice/start":
            if not self.stt:
                raise AvatarError(self.voice_error or "语音识别尚未配置。")
            with self.lock:
                if self.phase != "idle":
                    raise AvatarError("请等待当前回答结束后再录音。")
                self.phase, self.partial, self.error = "listening", "", ""
                self.activity += 1
            self.voice_id = uuid4().hex
            self.sequence = self.received = 0
            self.audio = asyncio.Queue(maxsize=20)
            self.voice_task = asyncio.create_task(self._recognize(self.voice_id, self.audio))
            return {"voiceId": self.voice_id, "maxSeconds": self.stt.max_seconds, "activity": self.activity}
        elif action in ("voice/audio", "voice/stop"):
            if not self.voice_id or data.get("voiceId") != self.voice_id or self.phase != "listening":
                raise AvatarError("录音已结束，请重新开始。")
            if action == "voice/audio":
                pcm = data.get("pcm")
                if (not isinstance(pcm, bytes) or not pcm or len(pcm) % 2 or len(pcm) > 6400
                        or data.get("sequence") != self.sequence):
                    await self._cancel_voice()
                    raise AvatarError("录音数据不完整，请重新录音。")
                if self.received + len(pcm) > int(self.stt.max_seconds * 32000):
                    await self._cancel_voice()
                    raise AvatarError("录音超过时长限制，请重新录音。")
                self.sequence += 1
                self.received += len(pcm)
            else:
                pcm = None
                with self.lock:
                    self.phase = "transcribing"
            try:
                self.audio.put_nowait(pcm)
            except asyncio.QueueFull:
                await self._cancel_voice()
                raise AvatarError("语音上传拥堵，本轮未发送，请重试。") from None
        elif action == "cancel":
            await self._cancel_voice()
            await asyncio.to_thread(self.cancel_answer)
        elif action == "end":
            self.ended.set()
            await self._cancel_voice()
            await asyncio.to_thread(self.cancel_answer)
        else:
            raise AvatarError("未知操作。")
        return {"ok": True}

    async def _recognize(self, voice_id, audio):
        async def chunks():
            while True:
                try:
                    chunk = await asyncio.wait_for(audio.get(), 5)
                except TimeoutError:
                    raise ASRError("麦克风数据中断，请重新录音。") from None
                if chunk is None:
                    return
                yield chunk

        def partial(text):
            with self.lock:
                self.partial = text

        try:
            text = await asyncio.wait_for(
                self.stt.backend.transcribe(chunks(), on_partial=partial),
                self.stt.max_seconds + self.stt.backend.timeout + 5,
            )
            if self.voice_id == voice_id:
                if not text.strip():
                    if self.mode == "continuous":
                        # A brief non-speech sound may trigger the local detector.
                        # Resume listening without submitting an empty question.
                        with self.lock:
                            self.phase, self.partial = "idle", ""
                        return
                    raise ASRError("没有识别到说话内容，请再试一次。")
                self.submit(text, voice=True)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            with self.lock:
                self.error = str(error) if isinstance(error, (ASRError, AvatarError)) else "语音识别失败，请重试。"
                self.phase = "idle"
        finally:
            if self.voice_id == voice_id:
                self.voice_id = None
                self.audio = None

    async def _cancel_voice(self):
        if self.voice_task and not self.voice_task.done():
            self.voice_id = None
            self.voice_task.cancel()
            await asyncio.gather(self.voice_task, return_exceptions=True)
        self.audio = None
        with self.lock:
            if self.phase in ("listening", "transcribing"):
                self.phase, self.partial = "idle", ""

    async def close(self):
        self.ended.set()
        await self._cancel_voice()
        await asyncio.to_thread(self.cancel_answer)

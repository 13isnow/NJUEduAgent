"""Conversation orchestration: one listening loop, at most one current reply."""

import asyncio
import logging

from .ASR.base import ASR
from .TTS.base import TTS
from .data import AudioIO, Detector, Event, Model, PCM, SpeakerSelection, VAD
from .interactive_chat_cfg import InteractiveChatCfg

log = logging.getLogger(__name__)


class InteractiveChat:
    def __init__(self, asr: ASR, tts: TTS, vad: VAD, detector: Detector, model: Model):
        self.asr, self.tts, self.vad = asr, tts, vad
        self.detector, self.model = detector, model
        self._active: asyncio.Task[None] | None = None
        self._running = False
        self._model_timeout_s: float | None = None

    @classmethod
    def from_config(cls, model: Model, cfg: InteractiveChatCfg | None = None) -> "InteractiveChat":
        """Load the existing speech backends once; model implements async reply(text)."""
        from .ASR import ASRService
        from .TTS import TTSService
        from .voice_in import TurnDetector, WebRTCVAD

        cfg = cfg or InteractiveChatCfg()
        cfg.validate()
        audio = cfg.audio_io_cfg
        chat = cls(
            asr=ASRService(cfg.asr_cfg, audio),
            tts=TTSService(cfg.tts_cfg, audio),
            vad=WebRTCVAD(cfg.vad_cfg, audio), detector=TurnDetector(cfg.detector_cfg, audio),
            model=model,
        )
        chat._model_timeout_s = cfg.model_cfg.timeout_s
        return chat

    async def run(self, audio: AudioIO, *, spk_name: SpeakerSelection) -> None:
        """Listen until the input closes or the caller cancels the session."""
        if self._running:
            raise RuntimeError("This chat is already running")
        self._running = True
        try:
            async with asyncio.TaskGroup() as tasks:
                try:
                    async for frame in audio.frames():
                        busy = self._active is not None and not self._active.done()
                        voiced = frame is not None and self.vad.is_speech(frame)
                        event = self.detector.push(frame, voiced, busy=busy)
                        if event is None:
                            continue
                        if event.kind is Event.START:
                            if busy:
                                self._interrupt(audio)
                                log.info("Interrupted previous reply")
                            log.info("Speech started")
                        elif event.kind is Event.END:
                            self._active = tasks.create_task(self._respond(event.pcm, audio, spk_name))
                        else:
                            log.info("Detector: %s", event.kind.name)
                finally:
                    self._interrupt(audio)
        finally:
            self.detector.reset()
            self._running = False

    def _interrupt(self, audio: AudioIO) -> None:
        task, self._active = self._active, None
        audio.stop_playback()
        if task is not None and not task.done():
            task.cancel()

    async def _respond(self, pcm: PCM, audio: AudioIO, spk_name: SpeakerSelection) -> None:
        # Even a backend that swallows cancellation cannot publish a stale result.
        task = asyncio.current_task()
        stage = "ASR"
        try:
            text = (await self.asr.transcribe(pcm)).strip()
            if task is not self._active or not text:
                return
            log.info("You: %s", text)
            stage = "model"
            async with asyncio.timeout(self._model_timeout_s):
                answer = (await self.model.reply(text)).strip()
            if task is not self._active or not answer:
                return
            stage = "TTS"
            speaker = spk_name() if callable(spk_name) else spk_name
            speech = await self.tts.synthesize(answer, spk_name=speaker)
            if task is not self._active or not speech:
                return
            stage = "playback"
            log.info("Assistant: %s", answer)
            await audio.play(speech)
        except Exception as exc:
            if task is self._active:
                log.warning("%s failed (%s): %s", stage, type(exc).__name__, exc)

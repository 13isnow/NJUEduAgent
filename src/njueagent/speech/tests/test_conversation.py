import asyncio
from contextlib import suppress
from types import SimpleNamespace
import unittest


from njueagent.speech.interactive_chat import InteractiveChat
from njueagent.speech.interactive_chat_cfg import AudioIOCfg, DetectorCfg, InteractiveChatCfg
from unittest.mock import patch

from njueagent.speech.voice_in import TurnDetector


class Harness:
    """Queue-backed microphone and controllable service stages; no timing sleeps."""

    def __init__(self, blocked):
        self.blocked = blocked
        self.entered = asyncio.Event()
        self.cancelled = asyncio.Event()
        self.release_old = asyncio.Event()
        self.new_played = asyncio.Event()
        self.queue = asyncio.Queue()
        self.calls = []
        self.speakers = []
        self.stops = 0
        audio = AudioIOCfg()
        cfg = DetectorCfg(start_ms=20, interrupt_ms=40, silence_ms=40, min_voice_ms=20,
                          preroll_ms=0, tail_ms=0)
        self.size = audio.frame_bytes
        self.chat = InteractiveChat(self, self, self, TurnDetector(cfg, audio), self)

    def feed(self, *values):
        for value in values:
            self.queue.put_nowait(bytes([value]) * self.size)

    async def frames(self):
        while (frame := await self.queue.get()) is not False:
            yield frame

    def is_speech(self, frame):
        return bool(frame[0])

    async def stage(self, name, value):
        self.calls.append((name, value))
        if (name, value) == (self.blocked, "1"):
            self.entered.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                self.cancelled.set()
                # Simulate a backend returning late despite cancellation.
                await self.release_old.wait()
        return value

    async def transcribe(self, pcm):
        return await self.stage("asr", str(pcm[0]))

    async def reply(self, text):
        return await self.stage("model", text)

    async def synthesize(self, text, *, spk_name):
        self.speakers.append(spk_name)
        await self.stage("tts", text)
        return bytes([int(text), 0])

    async def play(self, pcm):
        await self.stage("play", str(pcm[0]))
        if pcm[0] == 2:
            self.new_played.set()

    def stop_playback(self):
        self.stops += 1


class ConversationTests(unittest.IsolatedAsyncioTestCase):
    async def exercise_interrupt(self, blocked):
        h = Harness(blocked)
        listen = asyncio.create_task(h.chat.run(h, spk_name=lambda: "alice" if not h.cancelled.is_set() else "bob"))
        try:
            async with asyncio.timeout(3):
                h.feed(1, 0, 0)
                await h.entered.wait()
                h.feed(2)  # First frame is not enough to interrupt.
                h.feed(0, 2, 2)
                await h.cancelled.wait()
                self.assertEqual(h.stops, 1)
                h.feed(0, 0)
                await h.new_played.wait()  # Listening was never waiting for old work.
                h.release_old.set()
                h.queue.put_nowait(False)
                await listen
            stages = ["asr", "model", "tts", "play"]
            self.assertEqual([s for s, v in h.calls if v == "1"], stages[:stages.index(blocked) + 1])
            self.assertEqual([s for s, v in h.calls if v == "2"], stages)
            self.assertEqual(h.speakers, ["alice", "bob"] if blocked in ("tts", "play") else ["bob"])
        finally:
            h.release_old.set()
            if not listen.done():
                listen.cancel()
            with suppress(asyncio.CancelledError):
                await listen

    async def test_interrupt_asr(self):
        await self.exercise_interrupt("asr")

    async def test_interrupt_model(self):
        await self.exercise_interrupt("model")

    async def test_interrupt_tts(self):
        await self.exercise_interrupt("tts")

    async def test_interrupt_playback(self):
        await self.exercise_interrupt("play")

    async def test_configured_model_timeout_drops_only_that_turn(self):
        h = Harness(None)
        expired = asyncio.Event()

        async def reply(text):
            if text == "1":
                try:
                    await asyncio.Event().wait()
                finally:
                    expired.set()
            return text

        cfg = InteractiveChatCfg()
        cfg.model_cfg.timeout_s = 0.02
        with (patch("njueagent.speech.ASR.ASRService", return_value=h),
              patch("njueagent.speech.TTS.TTSService", return_value=h),
              patch("njueagent.speech.voice_in.WebRTCVAD", return_value=h),
              patch("njueagent.speech.voice_in.TurnDetector", return_value=h.chat.detector)):
            chat = InteractiveChat.from_config(SimpleNamespace(reply=reply), cfg)
        async with asyncio.timeout(3), asyncio.TaskGroup() as tasks:
            with self.assertLogs("njueagent.speech.interactive_chat", level="WARNING") as logs:
                listener = tasks.create_task(chat.run(h, spk_name="alice"))
                h.feed(1, 0, 0)
                await expired.wait()
                h.feed(2, 0, 0)
                await h.new_played.wait()
                h.queue.put_nowait(False)
                await listener
        self.assertIn("TimeoutError", logs.output[0])
        self.assertNotIn(("tts", "1"), h.calls)

    async def test_bad_turn_does_not_end_session(self):
        h = Harness(None)
        original = h.chat.model.reply

        async def fails_once(text):
            if text == "1":
                raise ValueError("backend offline")
            return await original(text)

        h.chat.model = SimpleNamespace(reply=fails_once)
        completed = asyncio.Event()
        async def frames():
            for value in (1, 0, 0):
                yield bytes([value]) * h.size
            # Let the first reply run to its immediate failure.
            await asyncio.sleep(0)
            for value in (2, 0, 0):
                yield bytes([value]) * h.size
            await h.new_played.wait()
            completed.set()

        audio = SimpleNamespace(frames=frames, play=h.play, stop_playback=h.stop_playback)
        with self.assertLogs("njueagent.speech.interactive_chat", level="WARNING") as logs:
            await asyncio.wait_for(h.chat.run(audio, spk_name="alice"), 3)
        self.assertIn("model failed", logs.output[0])
        self.assertTrue(completed.is_set())

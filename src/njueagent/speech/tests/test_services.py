import argparse
import asyncio
import importlib
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from njueagent.speech import ASRService, InteractiveChat, InteractiveChatCfg, STTService, TTSService
from njueagent.speech.interactive_chat_cfg import ASRCfg, AudioIOCfg, TTSCfg


class ServicesTests(unittest.IsolatedAsyncioTestCase):
    async def test_fun_asr_path_compatibility_and_pcm(self):
        engine = Mock()
        engine.generate.return_value = [{"text": "<|zh|>one"}, {"text": "two<|end|>"}]
        create = Mock(return_value=engine)
        with patch.dict(sys.modules, funasr=SimpleNamespace(AutoModel=create)):
            service = STTService()
        self.assertEqual(service.transcribe("old.wav"), "onetwo")
        engine.generate.assert_called_with(input="old.wav", language="zh", use_itn=True)
        create.assert_called_once_with(model="iic/SenseVoiceSmall", vad_model="fsmn-vad", device="cpu")

        with patch.dict(sys.modules, funasr=SimpleNamespace(AutoModel=create)):
            asr = ASRService(ASRCfg(), AudioIOCfg(sample_rate=32000))
        self.assertEqual(await asr.transcribe(np.full(3200, 16384, dtype="<i2").tobytes()), "onetwo")
        signal = engine.generate.call_args.kwargs["input"]
        self.assertEqual((signal.dtype, signal.size), (np.float32, 1600))
        self.assertAlmostEqual(float(signal[800]), 0.5, places=3)

    async def test_chattts_speaker_selection_and_playback_format(self):
        raw = np.array([[0.25] * 120])
        engine = Mock()
        engine.infer.return_value = [raw, -raw]
        engine.sample_random_speaker.return_value = "sample"
        chat = Mock(return_value=engine)
        chat.InferCodeParams = lambda spk_emb: spk_emb
        fake = {"ChatTTS": SimpleNamespace(Chat=chat),
                "tn.chinese.normalizer": SimpleNamespace(Normalizer=Mock()),
                "tn.english.normalizer": SimpleNamespace(Normalizer=Mock()),
                "numba": SimpleNamespace(jit=lambda **kw: lambda fn: fn)}
        with patch.dict(sys.modules, fake):
            backend = importlib.import_module("njueagent.speech.TTS.backend_chattts")
            with (patch.object(backend, "load_json", return_value={"a": "A", "b": "B"}),
                  patch.object(backend, "save_json_one_line") as save,
                  patch.object(backend, "play_pcm") as preview):
                tts = TTSService(TTSCfg(play=True), AudioIOCfg())
                for name, emb in (("a", "A"), ("b", "B"), ("random", "sample"), ("random", "sample")):
                    pcm = await tts.synthesize("answer", spk_name=name)
                    signal = np.frombuffer(pcm, dtype="<i2")
                    self.assertEqual(len(signal), 160)  # 10 ms at 16 kHz, both chunks.
                    self.assertGreater(signal[40], 0)
                    self.assertLess(signal[120], 0)
                    self.assertEqual(engine.infer.call_args.kwargs["params_infer_code"], emb)
                with self.assertRaisesRegex(ValueError, "Unknown speaker"):
                    await tts.synthesize("answer", spk_name="missing")
                engine.sample_random_speaker.assert_called_once()
                save.assert_called_once()
                preview.assert_not_called()

    async def test_legacy_mp3_service_and_cli(self):
        engine = Mock()
        engine.synthesize.return_value = "old.mp3"
        module = SimpleNamespace(TTS=Mock(return_value=engine))
        with patch.dict(sys.modules, {"njueagent.speech.TTS.backend_chattts": module}):
            with patch.object(sys, "argv", ["harness.py", "--tts", "--spk-name", "default"]):
                parser = argparse.ArgumentParser()
                parser.add_argument("--tts", action="store_true")  # Registered by harness.py.
                svc = TTSService(parser)
        self.assertEqual(svc.synthesize("old", "old.mp3"), "old.mp3")
        engine.synthesize.assert_called_with("old", stream=False, output_file="old.mp3", spk_name="default")
        svc.synthesize("new", spk_name="other")
        self.assertEqual(engine.synthesize.call_args.kwargs["spk_name"], "other")

    async def test_cancelled_worker_does_not_overlap_or_run_stale_queue(self):
        started, release = threading.Event(), threading.Event()
        calls = []

        def infer(text, *, spk_name):
            calls.append(text)
            if text == "old":
                started.set()
                release.wait(3)
            return b"\x01\x00"

        backend = SimpleNamespace(sample_rate=16000, synthesize_pcm=infer)
        with patch("njueagent.speech.TTS.service._load_backend", return_value=backend):
            tts = TTSService(TTSCfg(), AudioIOCfg())
        old = asyncio.create_task(tts.synthesize("old", spk_name="a"))
        try:
            self.assertTrue(await asyncio.to_thread(started.wait, 3))
            old.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await old
            queued = asyncio.create_task(tts.synthesize("obsolete", spk_name="b"))
            await asyncio.sleep(0)
            queued.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await queued
            new = asyncio.create_task(tts.synthesize("new", spk_name="b"))
            await asyncio.sleep(0)
            self.assertEqual(calls, ["old"])
        finally:
            release.set()
        self.assertEqual(await asyncio.wait_for(new, 3), b"\x01\x00")
        self.assertEqual(calls, ["old", "new"])

    async def test_config_factory(self):
        cfg = InteractiveChatCfg.from_cli(["--vad_cfg.mode", "3", "--tts_cfg.spk_name", "alice",
                                           "--audio_io_cfg.frame_ms", "10", "--asr_cfg.device", "cpu"])
        self.assertEqual(cfg.tts_cfg.spk_name, "alice")
        model = SimpleNamespace(reply=Mock())
        with (patch("njueagent.speech.ASR.ASRService") as asr,
              patch("njueagent.speech.TTS.TTSService") as tts,
              patch("njueagent.speech.voice_in.WebRTCVAD") as vad):
            chat = InteractiveChat.from_config(model, cfg)
        self.assertIsInstance(chat, InteractiveChat)
        self.assertIs(chat.asr, asr.return_value)
        self.assertIs(chat.tts, tts.return_value)
        self.assertIs(chat.model, model)
        asr.assert_called_once_with(cfg.asr_cfg, cfg.audio_io_cfg)
        tts.assert_called_once_with(cfg.tts_cfg, cfg.audio_io_cfg)
        vad.assert_called_once_with(cfg.vad_cfg, cfg.audio_io_cfg)

BACKENDS = {"chattts", "api"}

import argparse
import importlib
import os
from pathlib import Path

from njueagent.env import load_local_env



class TTSService:
    def __init__(self, parser: argparse.ArgumentParser):
        load_local_env(Path(__file__).resolve().parents[4] / ".env")
        parser.add_argument("--tts-backend", type=str, default=os.getenv("TTS_BACKEND", "chattts"), help=f"Text-to-speech backend to use. Available backends: {BACKENDS}")
        args, _ = parser.parse_known_args()

        if args.tts_backend not in BACKENDS:
            raise ValueError(f"Invalid backend: {args.tts_backend}. Available backends: {BACKENDS}")
        backend_name = "backend_" + args.tts_backend
        module = importlib.import_module(f".{backend_name}", package=__package__)
        self.tts = module.TTS(parser)
        self.avatar_output = None

    def set_avatar_output(self, session):
        """Route the existing PCM to the avatar instead of the local speaker."""
        if not hasattr(self.tts, 'iter_audio'):
            raise ValueError('数字人模式需要支持流式音频的 TTS 后端')
        self.avatar_output = session

    def synthesize(self, text: str, output_file: str | None = None, stream: bool = False) -> str | None:
        if self.avatar_output is not None:
            speech = self.start_stream(output_file)
            try:
                speech.feed(text)
                return speech.finish()
            except BaseException:
                speech.cancel()
                raise
        return self.tts.synthesize(text, stream=stream, output_file=output_file)

    def start_stream(self, output_file: str | None = None):
        from ..streaming import StreamingSpeech
        avatar = self.avatar_output
        return StreamingSpeech(self.tts, output_file, play=avatar is not None or self.tts.play_enabled,
                               player_factory=avatar.player_factory if avatar else None,
                               cancel_playback=avatar.interrupt if avatar else None)

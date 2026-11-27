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

    def synthesize(self, text: str, output_file: str | None = None, stream: bool = False) -> str | None:
        return self.tts.synthesize(text, stream=stream, output_file=output_file)

    def start_stream(self, output_file: str | None = None):
        from ..streaming import StreamingSpeech
        return StreamingSpeech(self.tts, output_file, play=self.tts.play_enabled)

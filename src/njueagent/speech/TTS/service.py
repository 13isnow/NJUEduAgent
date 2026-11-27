# backends = {"chattts", "edgetts"}
BACKENDS = {"chattts"}

import argparse
from email import parser
import importlib



class TTSService:
    def __init__(self, parser: argparse.ArgumentParser):
        parser.add_argument("--tts-backend", type=str, default="chattts", help=f"Text-to-speech backend to use. Available backends: {BACKENDS}")
        args, _ = parser.parse_known_args()

        if args.tts_backend not in BACKENDS:
            raise ValueError(f"Invalid backend: {args.tts_backend}. Available backends: {BACKENDS}")
        backend_name = "backend_" + args.tts_backend
        module = importlib.import_module(f".{backend_name}", package=__package__)
        self.tts = module.TTS(parser)

    def synthesize(self, text: str, output_file: str = "output.mp3", stream: bool = False) -> str:
        return self.tts.synthesize(text, stream=stream, output_file=output_file)
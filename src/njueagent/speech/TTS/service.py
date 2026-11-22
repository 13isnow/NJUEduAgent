backends = {"backend_chattts", "backend_edgetts"}

import argparse
from email import parser
import importlib



class TTSService:
    def __init__(self, parser: argparse.ArgumentParser, backend: str = "backend_edgetts"):
        if backend not in backends:
            raise ValueError(f"Invalid backend: {backend}. Available backends: {backends}")
        self.backend_name = backend
        
        module = importlib.import_module(f".{backend}", package=__package__)
        self.tts = module.TTS(parser)

    def synthesize(self, text: str, output_file: str = "output.mp3", stream: bool = False) -> str:
        return self.tts.synthesize(text, stream=stream, output_file=output_file)
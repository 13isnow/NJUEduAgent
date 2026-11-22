from typing import Protocol
import argparse

class TTSBackend(Protocol):

    def __init__(self, parser: argparse.ArgumentParser):
        ...

    def _add_extra_arguments(self, parser: argparse.ArgumentParser)->None:
        ...

    def synthesize(self, text: str, stream: bool, output_file: str):
        ...




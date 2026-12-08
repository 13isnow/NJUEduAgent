from typing import Protocol

from ..data import PCM


class TTSBackend(Protocol):
    sample_rate: int

    def synthesize_pcm(self, text: str, *, spk_name: str) -> PCM: ...

    def synthesize(self, text: str, stream: bool, output_file: str, *, spk_name: str) -> str: ...

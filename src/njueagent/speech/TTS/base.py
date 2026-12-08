from typing import Protocol

from ..data import PCM


class TTS(Protocol):
    async def synthesize(self, text: str, *, spk_name: str) -> PCM: ...

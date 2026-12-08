from typing import Protocol

from ..data import PCM


class ASR(Protocol):
    async def transcribe(self, pcm: PCM) -> str: ...

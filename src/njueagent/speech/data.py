"""Shared wire formats and the component contracts used by the conversation loop."""

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from enum import Enum, auto
from typing import Protocol, TypeAlias


PCM: TypeAlias = bytes  # Mono, signed little-endian PCM16 at the configured sample rate.
MicFrame: TypeAlias = PCM | None  # None marks a discontinuity, not silence.
SpeakerSelection: TypeAlias = str | Callable[[], str]


class Event(Enum):
    START = auto()
    END = auto()
    TOO_SHORT = auto()
    TOO_LONG = auto()
    INPUT_GAP = auto()


@dataclass(frozen=True)
class TurnEvent:
    kind: Event
    pcm: PCM = b""


class Model(Protocol):
    async def reply(self, text: str) -> str: ...


class VAD(Protocol):
    def is_speech(self, frame: PCM) -> bool: ...


class Detector(Protocol):
    def push(self, frame: MicFrame, voiced: bool, *, busy: bool) -> TurnEvent | None: ...
    def reset(self) -> None: ...


class AudioIO(Protocol):
    def frames(self) -> AsyncIterator[MicFrame]: ...
    async def play(self, pcm: PCM) -> None: ...
    def stop_playback(self) -> None: ...

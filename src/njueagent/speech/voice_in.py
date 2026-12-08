"""Frame-level VAD and utterance detection, independent of the audio device."""

from collections import deque

from .data import Event, MicFrame, PCM, TurnEvent
from .interactive_chat_cfg import AudioIOCfg, DetectorCfg, VADCfg


class WebRTCVAD:
    """
    用于人声识别的类, 输入一帧音频, 返回一个代表是否检测到语音的布尔值.
    """
    def __init__(self, cfg: VADCfg, audio: AudioIOCfg):
        import webrtcvad
        self._engine = webrtcvad.Vad(cfg.mode)
        self._rate = audio.sample_rate

    def is_speech(self, frame: PCM) -> bool:
        return self._engine.is_speech(frame, self._rate)


class TurnDetector:
    def __init__(self, cfg: DetectorCfg, audio: AudioIOCfg):
        self._frame_ms = audio.frame_ms
        self._frame_bytes = audio.frame_bytes
        self._start = self._to_frame(cfg.start_ms)
        self._interrupt = self._to_frame(cfg.interrupt_ms)
        self._silence = self._to_frame(cfg.silence_ms)
        self._preroll = self._to_frame(cfg.preroll_ms)
        self._min_voice = self._to_frame(cfg.min_voice_ms)
        self._max_turn = self._to_frame(cfg.max_turn_ms)
        self._tail = min(self._to_frame(cfg.tail_ms), self._silence)
        self._history: deque[PCM] = deque(maxlen=self._preroll + max(self._start, self._interrupt))
        self.reset()

    def _to_frame(self, ms: int) -> int:
        return (ms + self._frame_ms - 1) // self._frame_ms

    def reset(self) -> None:
        self._history.clear()
        self._utterance: list[PCM] | None = None
        self._voiced = self._quiet = self._length = 0
        self._discarding = False

    def push(self, frame: MicFrame, voiced: bool, busy: bool) -> TurnEvent | None:
        if frame is None:
            self.reset()
            return TurnEvent(Event.INPUT_GAP)
        if len(frame) != self._frame_bytes:
            raise ValueError(f"Expected a {self._frame_bytes}-byte microphone frame")

        if self._discarding:
            self._quiet = 0 if voiced else self._quiet + 1
            if self._quiet >= self._silence:
                self.reset()
            return None

        if self._utterance is None:
            self._history.append(frame)
            self._voiced = self._voiced + 1 if voiced else 0
            if self._voiced < (self._interrupt if busy else self._start):
                return None
            keep = self._preroll + self._voiced
            self._utterance = list(self._history)[-keep:]
            self._length = self._voiced  # Pre-roll does not count toward the limit.
            return TurnEvent(Event.START)

        self._utterance.append(frame)
        self._length += 1
        self._voiced += int(voiced)
        self._quiet = 0 if voiced else self._quiet + 1
        if self._quiet >= self._silence:
            trim = self._quiet - self._tail
            if self._voiced < self._min_voice:
                event = TurnEvent(Event.TOO_SHORT)
            else:
                frames = self._utterance[:-trim] if trim else self._utterance
                event = TurnEvent(Event.END, b"".join(frames))
            self.reset()
            return event
        if self._length >= self._max_turn:
            self._utterance = None
            self._discarding = True
            return TurnEvent(Event.TOO_LONG)
        return None

"""Frame-level VAD and utterance detection, independent of the audio device."""

from collections import deque

from .data import Event, MicFrame, PCM, TurnEvent
from .interactive_chat_cfg import AudioIOCfg, DetectorCfg, VADCfg


class WebRTCVAD:
    """
    用于人声识别的类, 输入一帧音频, 返回一个代表是否检测到语音的布尔值.
    """
    def __init__(self, vad_cfg: VADCfg, audio_io_cfg: AudioIOCfg):
        import webrtcvad
        self._engine = webrtcvad.Vad(vad_cfg.mode)
        self._rate = audio_io_cfg.sample_rate

    def is_speech(self, frame: PCM) -> bool:
        return self._engine.is_speech(frame, self._rate)


class TurnDetector:
    def __init__(self, detector_cfg: DetectorCfg, audio_io_cfg: AudioIOCfg):
        self._frame_ms = audio_io_cfg.frame_ms
        self._frame_bytes = audio_io_cfg.frame_bytes
        self._start = self._to_frame(detector_cfg.start_ms)
        self._interrupt = self._to_frame(detector_cfg.interrupt_ms)
        self._silence = self._to_frame(detector_cfg.silence_ms)
        self._preroll = self._to_frame(detector_cfg.preroll_ms)
        self._min_voice = self._to_frame(detector_cfg.min_voice_ms)
        self._max_turn = self._to_frame(detector_cfg.max_turn_ms)
        self._tail = min(self._to_frame(detector_cfg.tail_ms), self._silence)

        self._history: deque[PCM] = deque(maxlen=self._preroll + max(self._start, self._interrupt))
        self.reset()

    def _to_frame(self, ms: int) -> int:
        return (ms + self._frame_ms - 1) // self._frame_ms

    def reset(self) -> None:
        self._history.clear()
        self._utterance: list[PCM] | None = None
        #_voiced用于记录人声帧, _length用于记录总长度
        self._voiced = self._quiet = self._length = 0

    def push(self, frame: MicFrame, voiced: bool, busy: bool) -> TurnEvent | None:
        """
        用于判定当前事件并在需要时返回整段音频
        """
        #TODO(): 当前默认用户输入不会超过上限(60s), 后续需要完善流式输入输出避免此类问题
        if frame is None:
            self.reset()
            return TurnEvent(Event.INPUT_GAP)
        if len(frame) != self._frame_bytes:
            raise ValueError(f"Expected a {self._frame_bytes}-byte microphone frame")

        #目前还没有开口
        if self._utterance is None:
            self._history.append(frame)
            self._voiced  = self._voiced + 1 if voiced else 0
            threshold = self._interrupt if busy else self._start
            if self._voiced < threshold:
                return None
            self._utterance = list(self._history)[-(self._preroll+self._voiced):]
            self._length = self._voiced
            return TurnEvent(Event.START)

        #正在收集对话
        self._utterance.append(frame)
        self._length += 1
        self._voiced += int(voiced)
        self._quiet = 0 if voiced else self._quiet + 1

        #静默时间足够久
        if self._quiet >= self._silence:
            trim = self._quiet - self._tail
            if self._voiced < self._min_voice:
                event = TurnEvent(Event.TOO_SHORT)
            else:
                frames = self._utterance[:-trim] if trim else self._utterance
                event = TurnEvent(Event.END, b"".join(frames))
            self.reset()
            return event
        
        #对话时间达到上限(后续若完善了流式对话则不再存在上限)
        if self._length >= self._max_turn:
            event = TurnEvent(Event.END, b"".join(self._utterance))
            self.reset()
            return event

        #正在音频输入, 不作事件处理
        return None

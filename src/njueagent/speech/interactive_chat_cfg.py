"""The configuration tree. Every public dataclass field is a CLI option."""

import argparse
from dataclasses import dataclass, field, fields, is_dataclass
from math import isfinite
from pathlib import Path


@dataclass
class AudioIOCfg:
    #采样率, 默认16000Hz, 即每秒记录16000个点
    sample_rate: int = field(default=16_000, metadata={"description": "Sampling frequency in Hz for microphone, ASR input and speaker output."})
    frame_ms: int = field(default=20, metadata={"description": "Duration of one microphone frame in milliseconds (10, 20 or 30)."})
    input_device: str = field(default="", metadata={"description": "Microphone device index or name. Empty selects the system default."})
    output_device: str = field(default="", metadata={"description": "Speaker device index or name. Empty selects the system default."})
    latency: str = field(default="low", metadata={"description": "PortAudio latency preset for both devices: low or high."})
    capture_frames: int = field(default=20, metadata={"description": "Maximum number of microphone frames queued before the oldest is dropped."})
    poll_ms: int = field(default=5, metadata={"description": "Polling interval in milliseconds while waiting for audio hardware."})

    @property
    def frame_samples(self) -> int:
        """
        每帧采样点数
        """
        return self.sample_rate * self.frame_ms // 1000

    @property
    def frame_bytes(self) -> int:
        """
        每帧音频数据大小(单位字节), 
        """
        return self.frame_samples * 2  # The wire format is mono PCM16.


@dataclass
class DetectorCfg:
    #空闲时确认用户开口所需最少连续时间
    start_ms: int = field(default=60, metadata={"description": "Minimum duration of continuous detected speech required to confirm speech onset while idle."})
    #打断agent所需连续开口时间
    interrupt_ms: int = field(default=200, metadata={"description": "Minimum duration of continuous detected speech required to confirm an interruption while the previous response is being processed or played."})
    #确认用户说完所需最少连续时间
    silence_ms: int = field(default=600, metadata={"description": "Minimum duration of continuous non-speech required to mark the end of an utterance."})
    #开口前的一小段音频, 用于避免切掉字头
    preroll_ms: int = field(default=200, metadata={"description": "Maximum duration of buffered audio to retain before the first frame of the speech sequence that triggered onset detection."})
    #一句话至少所需时间
    min_voice_ms: int = field(default=120, metadata={"description": "Minimum cumulative duration of detected speech required to accept an utterance. Speech frames need not be consecutive."})
    #一句话最长允许时间
    max_turn_ms: int = field(default=60_000, metadata={"description": "Maximum utterance duration, including pauses but excluding pre-roll. An utterance is discarded if it reaches this limit before its end is detected."})
    #尾部保留
    tail_ms: int = field(default=100, metadata={"description": "Maximum trailing silence retained in the accepted utterance."})


@dataclass
class VADCfg:
    mode: int = field(default=2, metadata={"description": "WebRTC VAD aggressiveness, from 0 (least restrictive) to 3 (most restrictive)."})


@dataclass
class ServiceCfg:
    timeout_s: float = field(default=30.0, metadata={"description": "Time limit in seconds for one call to this service."})


@dataclass
class ASRCfg(ServiceCfg):
    model: str = "iic/SenseVoiceSmall"
    vad_model: str = "fsmn-vad"
    device: str = "cpu"
    language: str = "zh"


@dataclass
class TTSCfg(ServiceCfg):
    source: str = "custom"
    custom_path: str = str(Path(__file__).resolve().parents[3])
    spk_name: str = "random"
    play: bool = False  # Preview for the legacy file export only.


@dataclass
class InteractiveChatCfg:
    audio_io_cfg: AudioIOCfg = field(default_factory=AudioIOCfg)
    detector_cfg: DetectorCfg = field(default_factory=DetectorCfg)
    vad_cfg: VADCfg = field(default_factory=VADCfg)
    asr_cfg: ASRCfg = field(default_factory=ASRCfg)
    tts_cfg: TTSCfg = field(default_factory=TTSCfg)
    model_cfg: ServiceCfg = field(default_factory=ServiceCfg)

    @classmethod
    def from_cli(cls, argv: list[str] | None = None) -> "InteractiveChatCfg":
        cfg = cls()
        parser = argparse.ArgumentParser(description="Headless speech loop (echo reply for testing)")
        bindings = {}

        def register(node, prefix=""):
            for item in fields(node):
                name = prefix + item.name
                value = getattr(node, item.name)
                if is_dataclass(value):
                    register(value, name + ".")
                    continue
                option = {"action": argparse.BooleanOptionalAction} if item.type is bool else {"type": item.type}
                parser.add_argument("--" + name, default=argparse.SUPPRESS, **option,
                                    help=f"{item.metadata.get('description', item.name)} (default: {value!r})")
                bindings[name] = node, item.name

        register(cfg)
        for key, value in vars(parser.parse_args(argv)).items():
            node, attr = bindings[key]
            setattr(node, attr, value)
        try:
            cfg.validate()
        except ValueError as exc:
            parser.error(str(exc))
        return cfg

    def validate(self) -> None:
        audio, det = self.audio_io_cfg, self.detector_cfg
        if audio.sample_rate not in (8000, 16000, 32000, 48000) or audio.frame_ms not in (10, 20, 30):
            raise ValueError("WebRTC requires 8000/16000/32000/48000 Hz and 10/20/30 ms frames")
        if audio.capture_frames < 1 or audio.poll_ms < 1:
            raise ValueError("capture_frames and poll_ms must be positive")
        if audio.latency not in ("low", "high"):
            raise ValueError("audio_io_cfg.latency must be low or high")
        if self.vad_cfg.mode not in range(4):
            raise ValueError("vad_cfg.mode must be 0, 1, 2 or 3")
        if min(det.start_ms, det.interrupt_ms, det.silence_ms, det.min_voice_ms) <= 0 or min(det.preroll_ms, det.tail_ms) < 0:
            raise ValueError("detection thresholds must be positive; preroll_ms and tail_ms may be zero")

        def frames(ms: int) -> int:
            return (ms + audio.frame_ms - 1) // audio.frame_ms

        if frames(det.max_turn_ms) < max(frames(det.min_voice_ms), frames(det.start_ms), frames(det.interrupt_ms)) + frames(det.silence_ms):
            raise ValueError("max_turn_ms must allow a valid utterance and its ending silence")
        for name in ("asr_cfg", "model_cfg", "tts_cfg"):
            timeout = getattr(self, name).timeout_s
            if not isfinite(timeout) or timeout <= 0:
                raise ValueError(f"{name}.timeout_s must be finite and positive")

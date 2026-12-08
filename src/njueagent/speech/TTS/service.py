import argparse
import importlib

from .._inference import InferenceWorker, resample
from ..data import PCM
from ..interactive_chat_cfg import AudioIOCfg, TTSCfg
from .backend_base import TTSBackend


BACKENDS = {"chattts"}


def _load_backend(cfg: TTSCfg, name: str = "chattts") -> TTSBackend:
    return importlib.import_module(f".backend_{name}", package=__package__).TTS(cfg)


class FileTTSService:
    """Synchronous MP3 interface used by the command-line harness."""

    def __init__(self, parser: argparse.ArgumentParser):
        defaults = TTSCfg()
        parser.add_argument("--tts-backend", choices=sorted(BACKENDS), default="chattts")
        parser.add_argument("--source", default=defaults.source)
        parser.add_argument("--custom_path", default=defaults.custom_path)
        parser.add_argument("--spk-name", default=defaults.spk_name)
        parser.add_argument("--play", action="store_true")
        args, _ = parser.parse_known_args()
        self.cfg = TTSCfg(source=args.source, custom_path=args.custom_path,
                          spk_name=args.spk_name, play=args.play)
        self.tts = _load_backend(self.cfg, args.tts_backend)

    def synthesize(self, text: str, output_file: str = "output.mp3", stream: bool = False,
                   *, spk_name: str | None = None) -> str:
        speaker = self.cfg.spk_name if spk_name is None else spk_name
        return self.tts.synthesize(text, stream=stream, output_file=output_file, spk_name=speaker)


class TTSService:
    def __new__(cls, cfg: TTSCfg | argparse.ArgumentParser | None = None,
                audio: AudioIOCfg | None = None, *, parser: argparse.ArgumentParser | None = None):
        # Only the old harness constructor selects the synchronous file interface.
        if isinstance(cfg, argparse.ArgumentParser) or parser is not None:
            if audio is not None or (parser is not None and cfg is not None):
                raise TypeError("Pass either the legacy parser or speech configuration")
            return FileTTSService(parser if parser is not None else cfg)
        return super().__new__(cls)

    def __init__(self, cfg: TTSCfg | None = None, audio: AudioIOCfg | None = None):
        self.cfg = cfg or TTSCfg()
        self._backend = _load_backend(self.cfg)
        self._rate = (audio or AudioIOCfg()).sample_rate
        self._worker = InferenceWorker(self.cfg.timeout_s)

    async def synthesize(self, text: str, *, spk_name: str) -> PCM:
        def infer():
            pcm = self._backend.synthesize_pcm(text, spk_name=spk_name)
            if self._backend.sample_rate == self._rate:
                return pcm
            import numpy as np

            samples = np.frombuffer(pcm, dtype="<i2").astype("float32")
            samples = resample(samples, self._backend.sample_rate, self._rate)
            return np.rint(samples).clip(-32768, 32767).astype("<i2").tobytes()

        return await self._worker.call(infer)

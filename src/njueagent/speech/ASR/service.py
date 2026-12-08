import re

from .._inference import InferenceWorker, resample
from ..data import PCM
from ..interactive_chat_cfg import ASRCfg, AudioIOCfg


class _FunASR:
    def __init__(self, cfg: ASRCfg | None = None):
        from funasr import AutoModel

        self.cfg = cfg or ASRCfg()
        self.model = AutoModel(model=self.cfg.model, vad_model=self.cfg.vad_model, device=self.cfg.device)

    def _recognize(self, audio) -> str:
        result = self.model.generate(input=audio, language=self.cfg.language, use_itn=True)
        return "".join(re.sub(r"<\|[^|]*\|>", "", item.get("text") or "") for item in result or []).strip()


class ASRService(_FunASR):
    def __init__(self, cfg: ASRCfg | None = None, audio: AudioIOCfg | None = None):
        super().__init__(cfg)
        self._rate = (audio or AudioIOCfg()).sample_rate
        self._worker = InferenceWorker(self.cfg.timeout_s)

    async def transcribe(self, pcm: PCM) -> str:
        def infer():
            import numpy as np

            samples = np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768
            return self._recognize(resample(samples, self._rate, 16000))

        return await self._worker.call(infer)


class STTService(_FunASR):
    """Synchronous file API retained for the existing harness."""

    def transcribe(self, audio_path) -> str:
        return self._recognize(audio_path)

"""ChatTTS backend for interactive PCM synthesis and legacy MP3 export."""

from datetime import datetime
import math
from pathlib import Path
import random

import ChatTTS
from numba import jit
import numpy as np
from tn.chinese.normalizer import Normalizer as ChineseNormalizer
from tn.english.normalizer import Normalizer as EnglishNormalizer

from ..data import PCM
from ..interactive_chat_cfg import TTSCfg
from .utils import load_json, play_pcm, save_json_one_line

SPEAKER_FILE = Path(__file__).resolve().parents[4] / ".speaker.json"


class TTS:
    sample_rate = 24000  # ChatTTS native output.

    def __init__(self, cfg: TTSCfg):
        self.cfg = cfg
        self.chat = ChatTTS.Chat()
        self._load_normalizer(self.chat)
        kwargs = {"custom_path": cfg.custom_path} if cfg.source == "custom" else {}
        if not self.chat.load(source=cfg.source, **kwargs):
            raise RuntimeError(f"Failed to load ChatTTS from {cfg.source}")
        self.available_voices = load_json(SPEAKER_FILE)
        self._random_speaker = None

    def _speaker(self, name: str) -> str:
        if name == "random":
            # Match the original lifetime: one sampled voice per engine, not per sentence.
            if self._random_speaker is None:
                speaker = self.chat.sample_random_speaker()
                key = datetime.now().astimezone().isoformat(timespec="microseconds")
                save_json_one_line(SPEAKER_FILE, {key: speaker})
                self.available_voices[key] = speaker
                self._random_speaker = speaker
            return self._random_speaker
        if name not in self.available_voices:
            raise ValueError(f"Unknown speaker {name!r} in {SPEAKER_FILE.name}")
        return self.available_voices[name]

    def synthesize_pcm(self, text: str, *, spk_name: str) -> PCM:
        params = ChatTTS.Chat.InferCodeParams(spk_emb=self._speaker(spk_name))
        wavs = self.chat.infer(text, stream=False, split_text=True, params_infer_code=params)
        chunks = [np.ravel(w) for w in wavs if w is not None and np.size(w)]
        if not chunks:
            return b""
        return np.rint(np.clip(np.concatenate(chunks), -1, 1) * 32767).astype("<i2").tobytes()

    def synthesize(self, text: str, stream: bool, output_file: str, *, spk_name: str) -> str:
        import lameenc

        pcm = self.synthesize_pcm(text, spk_name=spk_name)
        if self.cfg.play:
            play_pcm(pcm, self.sample_rate)
        encoder = lameenc.Encoder()
        encoder.set_channels(1)
        encoder.set_in_sample_rate(self.sample_rate)
        encoder.set_bit_rate(96)
        encoder.set_quality(2)
        output_path = Path(output_file).expanduser().resolve()
        output_path.write_bytes(encoder.encode(pcm) + encoder.flush())
        return str(output_path)

    def _load_normalizer(self, chat: ChatTTS.Chat) -> None:

        chinese = ChineseNormalizer(remove_interjections=False)
        english = EnglishNormalizer()
        # english = EnglishNormalizer(input_case="cased", lang="en")
        # normalize_english = partial(
        #     english.normalize,
        #     verbose=False,
        #     punct_post_process=True,
        # )

        if not chat.normalizer.register("zh", chinese.normalize):
            raise RuntimeError("failed to register Chinese normalizer")

        if not chat.normalizer.register("en", english.normalize):
            raise RuntimeError("failed to register English normalizer")
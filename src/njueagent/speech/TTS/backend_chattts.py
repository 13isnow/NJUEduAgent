""""
来源: https://github.com/2noise/ChatTTS
"""

import argparse
import os
from typing import Optional, Dict
from pathlib import Path
import random
from numba import jit
import math
from datetime import datetime
from pathlib import Path

import ChatTTS
import lameenc
import numpy as np
from tn.chinese.normalizer import Normalizer as ChineseNormalizer
from tn.english.normalizer import Normalizer as EnglishNormalizer
#from nemo_text_processing.text_normalization.normalize import Normalizer as EnglishNormalizer

from .backend_base import TTSBackend
from .utils import play_audio, save_json_one_line, load_json

SPEAKER_FILE = Path(__file__).resolve().parents[4] / ".speaker.json"

class TTS:
    available_voices: Dict[str, Optional[str]] = dict()

    def __init__(self, parser: argparse.ArgumentParser):

        #处理命令行参数
        args, _ = self.add_extra_arguments(parser).parse_known_args()
        self.chat = ChatTTS.Chat()

        self._load_normalizer(self.chat)
        
        #加载模型
        loaded = False
        if os.path.isdir(args.custom_path) and args.source == "custom":
            loaded = self.chat.load(source="custom", custom_path=args.custom_path)
        else:
            loaded = self.chat.load(source=args.source)
        if not loaded:
            raise RuntimeError(f"failed to load ChatTTS model from source")

        #处理音色
        self.available_voices = load_json(SPEAKER_FILE)
        if args.spk_name == "random":
            self.spk = self.chat.sample_random_speaker()
            timestamp = datetime.now().astimezone().isoformat(timespec="microseconds")
            save_json_one_line(SPEAKER_FILE, {timestamp: self.spk})
        elif args.spk_name in self.available_voices:
            self.spk = self.available_voices[args.spk_name]
        else:
            raise ValueError(f"Invalid speaker: {args.spk_name}. You can refer to avaliable speakers from '.speak.json'")
        print(f"\nUsing speaker: {args.spk_name}\n\targs:{self.spk}")


        #是否直接音频输出
        def play_func(wavs: np.ndarray)->None:
            return
        self._play = play_audio if args.play else play_func


    def add_extra_arguments(self, parser: argparse.ArgumentParser)->argparse.ArgumentParser:
        parser.add_argument("--source", type=str, default="custom", help="source form [ huggingface(hf download), local(ckpt save to asset dir), custom(define) ]")
        parser.add_argument("--custom_path", type=str, default=str(Path(__file__).resolve().parents[4]), help="custom defined model path(include asset ckpt dir)")
        parser.add_argument("--spk-name", type=str, default="random", help="Speaker (empty to sample a random one)")
        parser.add_argument("--play", action="store_true", default=False, help="Play the generated audio")
        return parser

    def synthesize(self, text: str, stream: bool, output_file: str):

        wavs = self.chat.infer(text, stream=False, split_text=True,params_infer_code=ChatTTS.Chat.InferCodeParams(spk_emb=self.spk))

        self._play(wavs)

        output_path = Path(output_file).expanduser().resolve()
        pcm = np.rint(np.clip(wavs[0], -1, 1) * 32767).astype("<i2").tobytes()
        encoder = lameenc.Encoder()
        encoder.set_channels(1)
        encoder.set_in_sample_rate(24000)
        encoder.set_bit_rate(96)
        encoder.set_quality(2)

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

@jit(nopython=True)
def float_to_int16(audio: np.ndarray) -> np.ndarray:
    am = int(math.ceil(float(np.abs(audio).max())) * 32768)
    am = 32767 * 32768 // am
    return np.multiply(audio, am).astype(np.int16)

class ChatStreamer:
    """
    TODO():用于流式输出的类, 主要用于处理ChatTTS的流式输出(还需进一步完善)
    """
    def __init__(self, base_block_size=8000):
        self.base_block_size = base_block_size

    @staticmethod
    def _update_stream(history_stream_wav, new_stream_wav, thre):
        if history_stream_wav is not None:
            result_stream = np.concatenate([history_stream_wav, new_stream_wav], axis=1)
            is_keep_next = result_stream.shape[0] * result_stream.shape[1] < thre
            if random.random() > 0.1:
                print(
                    "update_stream",
                    is_keep_next,
                    [i.shape if i is not None else None for i in result_stream],
                )
        else:
            result_stream = new_stream_wav
            is_keep_next = result_stream.shape[0] * result_stream.shape[1] < thre

        return result_stream, is_keep_next

    @staticmethod
    def _accum(accum_wavs, stream_wav):
        if accum_wavs is None:
            accum_wavs = stream_wav
        else:
            accum_wavs = np.concatenate([accum_wavs, stream_wav], axis=1)
        return accum_wavs

    @staticmethod
    def batch_stream_formatted(stream_wav, output_format="PCM16_byte"):
        if output_format in ("PCM16_byte", "PCM16"):
            format_data = float_to_int16(stream_wav)
        else:
            format_data = stream_wav
        return format_data

    @staticmethod
    def formatted(data, output_format="PCM16_byte"):
        if output_format == "PCM16_byte":
            format_data = data.astype("<i2").tobytes()
        else:
            format_data = data
        return format_data

    @staticmethod
    def checkvoice(data):
        if np.abs(data).max() < 1e-6:
            return False
        else:
            return True

    @staticmethod
    def _subgen(data, thre=12000):
        for stard_idx in range(0, data.shape[0], thre):
            end_idx = stard_idx + thre
            yield data[stard_idx:end_idx]

    def generate(self, streamchat, output_format=None):
        assert output_format in ("PCM16_byte", "PCM16", None)
        curr_sentence_index = 0
        history_stream_wav = None
        article_streamwavs = None
        for stream_wav in streamchat:
            print(np.abs(stream_wav).max(axis=1))
            n_texts = len(stream_wav)
            n_valid_texts = (np.abs(stream_wav).max(axis=1) > 1e-6).sum()
            if n_valid_texts == 0:
                continue
            else:
                block_thre = n_valid_texts * self.base_block_size
                stream_wav, is_keep_next = ChatStreamer._update_stream(
                    history_stream_wav, stream_wav, block_thre
                )
                if is_keep_next:
                    history_stream_wav = stream_wav
                    continue
                else:
                    history_stream_wav = None
                    stream_wav = ChatStreamer.batch_stream_formatted(
                        stream_wav, output_format
                    )
                    article_streamwavs = ChatStreamer._accum(
                        article_streamwavs, stream_wav
                    )
                    if ChatStreamer.checkvoice(stream_wav[curr_sentence_index]):
                        for sub_wav in ChatStreamer._subgen(
                            stream_wav[curr_sentence_index]
                        ):
                            if ChatStreamer.checkvoice(sub_wav):
                                yield ChatStreamer.formatted(sub_wav, output_format)
                    elif curr_sentence_index < n_texts - 1:
                        curr_sentence_index += 1
                        print("add next sentence")
                        finish_stream_wavs = article_streamwavs[curr_sentence_index]

                        for sub_wav in ChatStreamer._subgen(finish_stream_wavs):
                            if ChatStreamer.checkvoice(sub_wav):
                                yield ChatStreamer.formatted(sub_wav, output_format)
                    else:
                        break
        if is_keep_next:
            if len(list(filter(lambda x: x is not None, stream_wav))) > 0:
                stream_wav = ChatStreamer.batch_stream_formatted(
                    stream_wav, output_format
                )
                if ChatStreamer.checkvoice(stream_wav[curr_sentence_index]):

                    for sub_wav in ChatStreamer._subgen(
                        stream_wav[curr_sentence_index]
                    ):
                        if ChatStreamer.checkvoice(sub_wav):
                            yield ChatStreamer.formatted(sub_wav, output_format)
                    article_streamwavs = ChatStreamer._accum(
                        article_streamwavs, stream_wav
                    )
        for i_text in range(curr_sentence_index + 1, n_texts):
            finish_stream_wavs = article_streamwavs[i_text]

            for sub_wav in ChatStreamer._subgen(finish_stream_wavs):
                if ChatStreamer.checkvoice(sub_wav):
                    yield ChatStreamer.formatted(sub_wav, output_format)

    def play(self, streamchat, wait=5):
        """
        这部分涉及外部设备调用, 目前还需处理一些问题
        """
        import pyaudio

        p = pyaudio.PyAudio()
        print(p.get_device_count())
        FORMAT = pyaudio.paInt16
        CHANNELS = 1
        RATE = 24000
        CHUNK = 1024

        stream_out = p.open(
            format=FORMAT,
            channels=CHANNELS,
            rate=RATE,
            output=True,
        )

        first_prefill_size = wait * RATE
        prefill_bytes = b""
        meet = False
        for i in self.generate(streamchat, output_format="PCM16_byte"):
            if not meet:
                prefill_bytes += i
                if len(prefill_bytes) > first_prefill_size:
                    meet = True
                    stream_out.write(prefill_bytes)
            else:
                stream_out.write(i)
        if not meet:
            stream_out.write(prefill_bytes)

        stream_out.stop_stream()
        stream_out.close()

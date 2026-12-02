"""Volcengine streaming speech input for the existing chat harness."""

import argparse
import asyncio
import math
import os
from pathlib import Path
from urllib.parse import urlsplit
import wave

from njueagent.env import load_local_env

from .backend_volcengine import VolcengineASR
from .microphone import microphone_chunks
from .protocol import ASRError

ASR_URL = 'wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_async'
ASR_RESOURCE = 'volc.seedasr.sauc.duration'


class STTService:
    def __init__(self, parser=None):
        load_local_env(Path(__file__).resolve().parents[4] / '.env')
        parser = parser or argparse.ArgumentParser()
        parser.add_argument('--asr-url', default=os.getenv('ASR_API_URL', ASR_URL))
        parser.add_argument('--asr-resource-id', default=os.getenv('ASR_RESOURCE_ID', ASR_RESOURCE))
        parser.add_argument('--asr-timeout', type=float, default=os.getenv('ASR_TIMEOUT_SECONDS', '15'))
        parser.add_argument('--asr-max-seconds', type=float, default=os.getenv('ASR_MAX_SECONDS', '60'))
        parser.add_argument('--asr-input-device', default=os.getenv('ASR_INPUT_DEVICE') or None,
                            help='Microphone device index or name')
        args, _ = parser.parse_known_args()
        key = (os.getenv('VOLCENGINE_ASR_API_KEY', '').strip()
               or os.getenv('VOLCENGINE_TTS_API_KEY', '').strip())
        if not key:
            raise ASRError('请在 .env 中配置 VOLCENGINE_ASR_API_KEY，或已有的火山语音 VOLCENGINE_TTS_API_KEY。')
        url = urlsplit(args.asr_url)
        if url.scheme != 'wss' or not url.hostname or url.username or url.password or url.fragment:
            raise ASRError('ASR_API_URL 必须是无内嵌凭据的 wss:// 地址。')
        if not args.asr_resource_id.strip():
            raise ASRError('ASR_RESOURCE_ID 不能为空。')
        if not math.isfinite(args.asr_timeout) or args.asr_timeout <= 0:
            raise ASRError('ASR_TIMEOUT_SECONDS 必须为正数。')
        if not math.isfinite(args.asr_max_seconds) or not 1 <= args.asr_max_seconds <= 300:
            raise ASRError('ASR_MAX_SECONDS 必须在 1 到 300 秒之间。')
        self.max_seconds = args.asr_max_seconds
        device = args.asr_input_device
        self.device = int(device) if device is not None and device.lstrip('-').isdigit() else device
        self.backend = VolcengineASR(key, args.asr_url, args.asr_resource_id, args.asr_timeout)

    @property
    def metrics(self):
        return self.backend.metrics

    def listen(self, *, on_partial=None, on_ready=None, on_stopped=None, stop_requested=None):
        options = {'device': self.device, 'max_seconds': self.max_seconds,
                   'on_ready': on_ready, 'on_stopped': on_stopped}
        if stop_requested is not None:
            options['stop_requested'] = stop_requested
        return asyncio.run(self.backend.transcribe(microphone_chunks(**options), on_partial=on_partial))

    def transcribe(self, audio_path, *, on_partial=None) -> str:
        """Stream a caller-provided 16 kHz mono PCM16 WAV, without making a copy."""
        try:
            with wave.open(str(audio_path), 'rb') as audio:
                if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getcomptype()) != (1, 2, 16000, 'NONE'):
                    raise ASRError('音频文件必须为 16000 Hz、单声道、16 位 PCM WAV。')
                if audio.getnframes() > self.max_seconds * 16000:
                    raise ASRError('音频超过 ASR_MAX_SECONDS 设置的最长时长。')
                async def chunks():
                    while data := audio.readframes(3200):
                        yield data
                        await asyncio.sleep(len(data) / 32000)
                return asyncio.run(self.backend.transcribe(chunks(), on_partial=on_partial))
        except (OSError, wave.Error, EOFError):
            raise ASRError('无法读取 WAV 音频文件，请检查路径和格式。') from None

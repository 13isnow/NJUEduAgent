"""Concurrent audio upload and revised transcripts from Doubao streaming ASR."""

import asyncio
import json
from time import monotonic
from uuid import uuid4

from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus, WebSocketException

from .protocol import ASRError, MAX_PAYLOAD, parse_response, request_frame


class VolcengineASR:
    def __init__(self, api_key, url, resource_id, timeout=15):
        self.api_key = api_key
        self.url = url
        self.resource_id = resource_id
        self.timeout = timeout
        self.metrics = {}

    async def transcribe(self, chunks, *, on_partial=None) -> str:
        started = monotonic()
        self.metrics = {'chunks': 0, 'audio_seconds': 0.0}
        request_id = str(uuid4())
        headers = {'X-Api-Key': self.api_key, 'X-Api-Resource-Id': self.resource_id,
                   'X-Api-Request-Id': request_id, 'X-Api-Connect-Id': request_id}
        payload = {'user': {'uid': 'njueagent'},
                   'audio': {'format': 'pcm', 'codec': 'raw', 'rate': 16000,
                             'bits': 16, 'channel': 1},
                   'request': {'model_name': 'bigmodel', 'enable_itn': True,
                               'enable_punc': True, 'enable_ddc': False,
                               'show_utterances': True, 'result_type': 'full',
                               'enable_nonstream': True}}
        latest = ''
        sent_last = False
        tasks = []

        def accept(frame):
            nonlocal latest
            response = parse_response(frame)
            text = response.text
            if text is not None and text != latest:
                latest = text
                if text:
                    self.metrics.setdefault('first_text_seconds', round(monotonic() - started, 3))
                if on_partial:
                    on_partial(text)  # Full replacement, including corrections.
            return response.final

        try:
            async with connect(self.url, additional_headers=headers, compression=None,
                               open_timeout=self.timeout, close_timeout=2,
                               ping_interval=10, ping_timeout=self.timeout,
                               max_size=MAX_PAYLOAD, max_queue=16) as socket:
                await asyncio.wait_for(socket.send(request_frame(json.dumps(payload).encode(), 1)), self.timeout)
                # Validate authentication and parameters before opening the microphone.
                if accept(await asyncio.wait_for(socket.recv(), self.timeout)):
                    raise ASRError('ASR 在开始接收音频前结束了会话。')

                async def send_audio():
                    nonlocal sent_last
                    sequence = 2
                    async for chunk in chunks:
                        if not isinstance(chunk, bytes) or len(chunk) % 2:
                            raise ASRError('ASR 输入必须是完整的 PCM16 音频采样。')
                        if not chunk:
                            continue
                        if len(chunk) > 6400:
                            raise ASRError('ASR 单包音频不能超过 200 毫秒。')
                        await asyncio.wait_for(socket.send(request_frame(chunk, sequence, audio=True)), self.timeout)
                        sequence += 1
                        self.metrics['chunks'] += 1
                        self.metrics['audio_seconds'] += len(chunk) / 32000
                    if not self.metrics['chunks']:
                        raise ASRError('未采集到音频，请重新录音。')
                    sent_last = True
                    self.metrics['recording_end_seconds'] = round(monotonic() - started, 3)
                    await asyncio.wait_for(socket.send(request_frame(b'', sequence, audio=True, final=True)), self.timeout)

                async def receive_text():
                    while True:
                        if sent_last and monotonic() - started - self.metrics['recording_end_seconds'] > self.timeout:
                            raise ASRError('等待 ASR 最终识别结果超时，请重试。')
                        try:
                            frame = await asyncio.wait_for(socket.recv(), .2)
                        except TimeoutError:
                            # Silence can produce no revisions on the optimized endpoint.
                            # Apply the result deadline after the bounded audio source ends.
                            continue
                        if accept(frame):
                            if not sent_last:
                                raise ASRError('ASR 在音频上传完成前结束，未提交不完整识别文字。')
                            return latest.strip()

                tasks = [asyncio.create_task(send_audio()), asyncio.create_task(receive_text())]
                try:
                    _, text = await asyncio.gather(*tasks)
                finally:
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
                self.metrics['finished_seconds'] = round(monotonic() - started, 3)
                self.metrics['final_wait_seconds'] = round(self.metrics['finished_seconds'] - self.metrics['recording_end_seconds'], 3)
                return text
        except InvalidStatus as error:
            status = error.response.status_code
            raise ASRError(f'火山 ASR 连接被拒绝（HTTP {status}）；请检查语音 API Key、ASR 2.0 开通状态和资源 ID。') from None
        except (TimeoutError, OSError, WebSocketException) as error:
            raise ASRError(f'ASR 连接中断或超时（{type(error).__name__}），本轮文字未提交，请重试。') from None
        finally:
            await chunks.aclose()

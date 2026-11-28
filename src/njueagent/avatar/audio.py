"""LiveKit avatar audio protocol: PCM stream + end marker + playback RPC.

Compatible with livekit.agents.voice.avatar.DataStreamAudioOutput's wire protocol.
Using the transport SDK keeps the existing LangChain/OpenAI dependencies intact.
"""

import asyncio
import json
import math
from time import monotonic
from uuid import uuid4

from .config import AvatarError


class AvatarAudio:
    def __init__(self, room, avatar_identity, timeout):
        self.room = room
        self.identity = avatar_identity
        self.timeout = timeout
        self.writer = None
        self.finished = asyncio.Event()
        self.cancelled = False
        self.interrupted = False
        self.broken = False
        self.sent = 0
        self.started = 0.0
        self._pending = False
        self._ending = False
        self._operation = None
        room.local_participant.register_rpc_method("lk.playback_finished", self._on_finished)

    def _on_finished(self, data):
        if data.caller_identity != self.identity:
            return "reject"
        try:
            event = json.loads(data.payload)
            position = event["playback_position"]
            if (not isinstance(event["interrupted"], bool) or not isinstance(position, (float, int))
                    or not math.isfinite(position) or position < 0):
                raise ValueError
        except (ValueError, TypeError, KeyError):
            return "reject"
        if self._pending:
            self.interrupted = event["interrupted"]
            if not self.cancelled and (not self._ending or position + .1 < self.sent / 48000):
                self.broken = True
            self._pending = False
            self.finished.set()
        return "ok"

    async def begin(self):
        if self.broken or self._pending:
            raise AvatarError("数字人音频会话已失去同步，请退出后重新启动。")
        self.cancelled = self.interrupted = False
        self._ending = False
        self.finished.clear()
        self.sent = 0
        self.started = monotonic()

    async def write(self, pcm):
        if self.cancelled or self.broken:
            raise AvatarError("数字人播放已中断。")
        if not pcm or len(pcm) % 2:
            raise AvatarError("数字人需要完整的单声道 24 kHz PCM16 音频帧。")
        self._operation = asyncio.current_task()
        try:
            if self.writer is None:
                self.writer = await self.room.local_participant.stream_bytes(
                    name="AUDIO_" + uuid4().hex, topic="lk.audio_stream",
                    destination_identities=[self.identity],
                    attributes={"sample_rate": "24000", "num_channels": "1"},
                )
                self._pending = True
            for offset in range(0, len(pcm), 4800):
                # 100 ms frames keep large provider chunks bounded as well.
                # Send at most ~1 second ahead; TTS queues provide backpressure.
                delay = self.sent / 48000 - (monotonic() - self.started) - 1
                if delay > 0:
                    await asyncio.sleep(delay)
                if self.broken or self.cancelled:
                    raise AvatarError("数字人播放已中断。")
                frame = pcm[offset:offset + 4800]
                await self.writer.write(frame)
                self.sent += len(frame)
        finally:
            self._operation = None

    async def finish(self):
        if self.cancelled:
            return
        if self.broken:
            raise AvatarError("数字人音频提前结束，请重启会话。")
        self._operation = asyncio.current_task()
        try:
            self._ending = True
            if self.writer is not None:
                writer, self.writer = self.writer, None
                await writer.aclose()  # stream trailer marks utterance end
            if self.sent:
                try:
                    await asyncio.wait_for(self.finished.wait(), self.sent / 48000 + self.timeout)
                except TimeoutError:
                    self.broken = True
                    raise AvatarError("未收到数字人播放完成通知，请检查连接并重启会话。") from None
                if (self.interrupted or self.broken) and not self.cancelled:
                    self.broken = True
                    raise AvatarError("数字人提前中断了回答，请重启会话。")
        finally:
            self._operation = None

    async def abort(self):
        if self.cancelled:
            return
        self.cancelled = True
        self._ending = True
        # Cancel and await an in-flight capture/end before opening another stream.
        operation = self._operation
        if operation and operation is not asyncio.current_task():
            operation.cancel()
            await asyncio.gather(operation, return_exceptions=True)
        try:
            if self.writer is not None:
                writer, self.writer = self.writer, None
                await asyncio.wait_for(writer.aclose(), 3)
            if self._pending:
                await self.room.local_participant.perform_rpc(
                    destination_identity=self.identity, method="lk.clear_buffer", payload="",
                    response_timeout=3,
                )
                # Do not let a late acknowledgement finish the next turn.
                await asyncio.wait_for(self.finished.wait(), 3)
        except Exception:
            self.broken = True
        finally:
            self.finished.set()


class AvatarPlayer:
    """Synchronous sink for StreamingSpeech's existing playback worker."""

    metric_name = "first_avatar_audio_sent_seconds"

    def __init__(self, session):
        self.session = session

    def start(self):
        self.session.call(self.session.begin_audio())

    def write(self, pcm):
        self.session.call(self.session.write_audio(pcm))
        return False

    def stop(self):
        audio = self.session.audio
        self.session.call(audio.finish(), timeout=audio.sent / 48000 + self.session.settings.timeout + 5)

    def abort(self):
        self.session.interrupt()

    def close(self):
        pass  # the room is shared across turns and owned by the application

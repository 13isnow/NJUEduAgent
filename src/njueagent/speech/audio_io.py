"""Local microphone and speaker transport for configured mono PCM16."""

import asyncio
from collections import deque
from collections.abc import AsyncIterator
from contextlib import ExitStack
from dataclasses import dataclass
import sys
from time import monotonic

from .data import MicFrame, PCM
from .interactive_chat_cfg import AudioIOCfg


def _device(value: str) -> int | str | None:
    return int(value) if value.isdecimal() else value or None


@dataclass
class _Playback:
    pcm: PCM
    offset: int = 0
    drain_at: float | None = None


class SoundDeviceAudio:
    """
    负责音频的输入输出:
        - 将输入的音频逐帧交给主循环
        - 播放TTS生成的音频
    """

    def __init__(self, audio_io_cfg: AudioIOCfg):
        self._cfg = audio_io_cfg
        self.input_device = _device(audio_io_cfg.input_device)
        self.output_device = _device(audio_io_cfg.output_device)
        self._silence = bytes(audio_io_cfg.frame_bytes)
        self._capture: deque[tuple[int, MicFrame]] = deque(maxlen=audio_io_cfg.capture_frames)
        self._next_sequence = 0
        self._stack: ExitStack | None = None
        self._input = None
        self._output = None
        self._output_latency = 0.0
        self._playing: _Playback | None = None

    def __enter__(self):
        if self._stack is not None:
            raise RuntimeError("Audio devices are already open")
        import sounddevice as sd

        self._capture.clear()
        self._next_sequence = 0
        with ExitStack() as stack:
            stage = "microphone"
            try:
                microphone = sd.RawInputStream(
                    device=self.input_device,
                    callback=self._capture_callback,
                    **self._device_settings(sd, self.input_device, "input"),
                )
                stack.callback(microphone.close)

                stage = "speaker"
                speaker = sd.RawOutputStream(
                    device=self.output_device,
                    callback=self._playback_callback,
                    **self._device_settings(sd, self.output_device, "output"),
                )
                stack.callback(speaker.close)
                self._output_latency = speaker.latency
                speaker.start()
                stage = "microphone"
                microphone.start()
            except (sd.PortAudioError, ValueError) as exc:
                raise RuntimeError(
                    f"Cannot open {stage} at {self._cfg.sample_rate} Hz mono PCM16: {exc}"
                ) from exc

            self._input = microphone
            self._output = speaker
            self._stack = stack.pop_all()
        return self

    def __exit__(self, exc_type, exc, tb):
        stack, self._stack = self._stack, None
        self.stop_playback()
        self._input = self._output = None
        if stack is not None:
            stack.close()

    def _device_settings(self, sd, device, kind):
        settings = {
            "samplerate": self._cfg.sample_rate,
            "blocksize": self._cfg.frame_samples,
            "channels": 1,
            "dtype": "int16",
            "latency": self._cfg.latency,
        }
        if sys.platform == "win32":
            host = sd.query_hostapis(sd.query_devices(device, kind=kind)["hostapi"])
            if "wasapi" in host["name"].lower():
                settings["extra_settings"] = sd.WasapiSettings(auto_convert=True)
        return settings

    def _capture_callback(self, indata, frames, timing, status):
        if frames != self._cfg.frame_samples or status.input_overflow or status.input_underflow:
            payload = None
        else:
            payload = bytes(indata)
        self._capture.append((self._next_sequence, payload))
        self._next_sequence += 1

    async def frames(self) -> AsyncIterator[MicFrame]:
        """Yield mic frames, or None to mark a discontinuity before audio resumes."""
        microphone = self._input
        if microphone is None:
            raise RuntimeError("Microphone is not open")

        expected_sequence = 0
        while self._input is microphone:
            # Poll the bounded deque instead of scheduling unbounded notifications.
            try:
                sequence, payload = self._capture.popleft()
            except IndexError:
                if not microphone.active:
                    raise RuntimeError("Microphone stream stopped unexpectedly")
                await asyncio.sleep(self._cfg.poll_ms / 1000)
                continue

            if sequence != expected_sequence or payload is None:
                yield None
            expected_sequence = sequence + 1
            if payload is not None:
                yield payload

    def _playback_callback(self, outdata, frames, timing, status):
        length = frames * 2
        silence = self._silence if length == self._cfg.frame_bytes else bytes(length)
        outdata[:] = silence
        playback = self._playing
        if playback is None or playback.drain_at is not None:
            return

        end = min(playback.offset + length, len(playback.pcm))
        count = end - playback.offset
        outdata[:count] = playback.pcm[playback.offset:end]
        if self._playing is not playback:
            outdata[:] = silence
            return

        playback.offset = end
        if end == len(playback.pcm):
            delay = self._output_latency
            if timing.outputBufferDacTime > 0:
                delay = max(0.0, timing.outputBufferDacTime - timing.currentTime)
            playback.drain_at = monotonic() + delay + count / (self._cfg.sample_rate * 2)

    async def play(self, pcm: PCM) -> None:
        """Play PCM until drained, stopped, or cancelled by the caller."""
        speaker = self._output
        if speaker is None:
            raise RuntimeError("Speaker is not open")
        if len(pcm) % 2:
            raise ValueError("PCM16 audio must contain whole samples")
        if not pcm:
            return
        if self._playing is not None:
            raise RuntimeError("Speaker is already playing a reply")

        playback = _Playback(pcm)
        self._playing = playback
        try:
            while self._playing is playback:
                deadline = playback.drain_at
                if deadline is not None and monotonic() >= deadline:
                    break
                if not speaker.active:
                    raise RuntimeError("Speaker stream stopped unexpectedly")
                await asyncio.sleep(self._cfg.poll_ms / 1000)
        finally:
            if self._playing is playback:
                self.stop_playback()

    def stop_playback(self) -> None:
        """Drop unsubmitted audio; samples handed to the device may drain."""
        self._playing = None

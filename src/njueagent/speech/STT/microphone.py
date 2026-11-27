"""Bounded in-memory microphone capture; Enter stops and Ctrl+C cancels."""

import asyncio
import os
from queue import Empty, Full, Queue
import select
import sys
from time import monotonic

import sounddevice as sd

from .protocol import ASRError


def enter_pressed() -> bool:
    if os.name == 'nt':
        import msvcrt
        while msvcrt.kbhit():
            char = msvcrt.getwch()
            if char == '\x03':
                raise KeyboardInterrupt
            if char in ('\r', '\n'):
                return True
        return False
    try:
        ready, _, _ = select.select([sys.stdin], [], [], 0)
    except (OSError, ValueError, TypeError):
        raise ASRError('当前控制台不支持实时录音按键；请在 PyCharm Terminal 或系统终端运行。') from None
    if ready:
        sys.stdin.readline()
        return True
    return False


async def microphone_chunks(*, device=None, max_seconds=60, stop_requested=enter_pressed,
                            on_ready=None, on_stopped=None):
    queue = Queue(maxsize=200)  # Four seconds of 20 ms capture blocks.
    failures = []
    pending = bytearray()

    def collect(data, frames, time_info, status):
        if status:
            if not failures:
                failures.append(ASRError('麦克风采集发生溢出或设备异常，请重新录音。'))
            return
        try:
            pcm = bytes(data)
            if sys.byteorder != 'little':
                import array
                samples = array.array('h', pcm)
                samples.byteswap()
                pcm = samples.tobytes()
            queue.put_nowait(pcm)
        except Full:
            if not failures:
                failures.append(ASRError('音频发送过慢，录音缓冲已满；请检查网络后重试。'))

    try:
        with sd.RawInputStream(samplerate=16000, blocksize=320, channels=1,
                               dtype='int16', device=device, callback=collect):
            started = monotonic()
            if on_ready:
                on_ready()
            while monotonic() - started < max_seconds and not stop_requested():
                if failures:
                    raise failures[0]
                try:
                    chunk = queue.get_nowait()
                except Empty:
                    await asyncio.sleep(.02)
                else:
                    pending.extend(chunk)
                    while len(pending) >= 6400:
                        yield bytes(pending[:6400])
                        del pending[:6400]
        if failures:
            raise failures[0]
        while not queue.empty():
            pending.extend(queue.get_nowait())
        while pending:
            yield bytes(pending[:6400])
            del pending[:6400]
        if on_stopped:
            on_stopped()
    except sd.PortAudioError:
        raise ASRError('无法打开麦克风，请检查系统麦克风权限、输入设备及 16000 Hz 单声道支持。') from None

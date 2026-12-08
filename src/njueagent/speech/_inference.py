"""Shared primitives for blocking engine calls and waveform resampling."""

import asyncio
from collections.abc import Callable
from math import gcd
from typing import TypeVar

R = TypeVar("R")


class InferenceWorker:
    def __init__(self, timeout_s: float):
        self._timeout = timeout_s
        self._slot = asyncio.Lock()

    async def call(self, fn: Callable[[], R]) -> R:
        async with asyncio.timeout(self._timeout):
            await self._slot.acquire()
            task = asyncio.create_task(asyncio.to_thread(fn))
            # Cancellation stops the waiter, not the native engine using this slot.
            task.add_done_callback(self._finished)
            return await asyncio.shield(task)

    def _finished(self, task: asyncio.Task) -> None:
        self._slot.release()
        if not task.cancelled():
            task.exception()


def resample(samples, src: int, dst: int):
    if src == dst or not samples.size:
        return samples
    from scipy.signal import resample_poly

    factor = gcd(src, dst)
    return resample_poly(samples, dst // factor, src // factor)

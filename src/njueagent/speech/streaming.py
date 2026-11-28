"""Bounded text -> TTS -> audio pipeline for command-line conversations."""

from __future__ import annotations

import json
from pathlib import Path
from queue import Empty, Full, Queue
import re
from threading import Event, Thread
from time import monotonic

import lameenc
import numpy as np


class SentenceBuffer:
    """Keep token fragments until a sentence or a bounded clause is ready."""

    def __init__(self, max_chars: int = 100, first_chunk_chars: int = 0):
        self.pending = ""
        self.max_chars = max_chars
        if max_chars < 1 or not 0 <= first_chunk_chars <= max_chars:
            raise ValueError('Invalid sentence length limits')
        self.first_chunk_chars = first_chunk_chars

    def _take(self, end: int) -> str:
        part, self.pending = self.pending[:end].strip(), self.pending[end:]
        if part:
            # Only shorten the opening segment, preserving normal sentence
            # lengths for the rest of the response and later model steps.
            self.first_chunk_chars = 0
        return part

    def feed(self, text: str) -> list[str]:
        self.pending += text
        ready = []
        while self.pending:
            limit = self.first_chunk_chars or self.max_chars
            match = re.search(r'[。！？!?；;\n]|\.(?=\s)', self.pending)
            if self.first_chunk_chars:
                # A short opening clause can be spoken before its sentence is
                # complete. Ignore tiny greetings and commas within numbers.
                clause = next((m for m in re.finditer(r'[，：]|(?<!\d)[,:](?!\d)', self.pending)
                               if m.end() >= 8), None)
                if clause and (match is None or clause.end() < match.end()):
                    match = clause
            if match and match.end() <= limit:
                end = match.end()
            elif len(self.pending) >= limit:
                prefix = self.pending[:limit]
                boundary = r'[，、\s]|(?<!\d),(?!\d)' if self.first_chunk_chars else r'[，,、\s]'
                breaks = list(re.finditer(boundary, prefix))
                end = breaks[-1].end() if breaks and breaks[-1].end() >= limit // 2 else limit
                if self.first_chunk_chars:
                    # Do not use the short opening limit to cut an English word,
                    # formula or decimal. The usual 100-character bound remains.
                    token = next((m for m in re.finditer(r"[A-Za-z0-9][A-Za-z0-9_.,+'’-]*", self.pending)
                                  if m.start() < end <= m.end()), None)
                    if token:
                        if token.start() > 0:
                            end = token.start()
                        elif token.end() < len(self.pending):
                            end = min(token.end(), self.max_chars)
                        elif len(self.pending) >= self.max_chars:
                            end = self.max_chars
                        else:
                            break
            else:
                break
            part = self._take(end)
            if part:
                ready.append(part)
        return ready

    def flush(self) -> list[str]:
        tail = self._take(len(self.pending))
        return [tail] if tail else []


class StreamingSpeech:
    """One synthesis worker and one playback worker; ChatTTS stays serial.

    Audio stays in memory unless an output file is explicitly requested.
    Explicit exports write a partial MP3, renamed only after success.
    """

    def __init__(self, backend, output_file: str | None = None, play: bool = False, player_factory=None,
                 cancel_playback=None):
        self.backend = backend
        self.output_path = Path(output_file).expanduser().resolve() if output_file is not None else None
        self.partial_path = (self.output_path.with_name(self.output_path.stem + '.partial.mp3')
                             if self.output_path is not None else None)
        self.play = play
        self.player_factory = player_factory
        self.cancel_playback = cancel_playback
        self.sentences = SentenceBuffer(first_chunk_chars=getattr(backend, 'first_chunk_chars', 0))
        self.text_queue = Queue(maxsize=8)
        self.audio_queue = Queue(maxsize=12)
        self.stopped = Event()
        self.generated = Event()
        self.error = None
        self.started = monotonic()
        self.metrics = {'utterances': 0, 'chunks': 0, 'samples': 0, 'underflows': 0}
        self.worker = Thread(target=self._generate, name='tts-synthesis', daemon=True)
        self.player = Thread(target=self._play, name='tts-playback', daemon=True) if play else None
        self.worker.start()
        if self.player:
            self.player.start()

    def _mark(self, name):
        self.metrics.setdefault(name, round(monotonic() - self.started, 3))

    def _put(self, queue, value):
        while not self.stopped.is_set():
            try:
                queue.put(value, timeout=.1)
                return
            except Full:
                pass
        self._check_error()
        raise RuntimeError('Speech was cancelled')

    def _check_error(self):
        if self.error is not None:
            raise RuntimeError(f'Streaming speech failed: {self.error}') from self.error

    def feed(self, text: str):
        self._check_error()
        if text:
            self._mark('first_text_seconds')
        for sentence in self.sentences.feed(text):
            self._mark('first_segment_seconds')
            self._put(self.text_queue, sentence)

    def mark_text_received(self):
        """Record raw model-text arrival before application output validation."""
        self._mark('first_text_seconds')

    def flush_text(self):
        for sentence in self.sentences.flush():
            self._mark('first_segment_seconds')
            self._put(self.text_queue, sentence)

    def finish(self) -> str | None:
        self._mark('llm_done_seconds')
        self.flush_text()
        self._put(self.text_queue, None)
        self.worker.join()
        if self.player:
            self.player.join()
        self._mark('finished_seconds')
        self._save_metrics()
        self._check_error()
        return str(self.output_path) if self.output_path is not None and self.metrics['samples'] else None

    def cancel(self):
        self.stopped.set()
        if self.cancel_playback:
            self.cancel_playback()
        self.backend.interrupt()
        self.worker.join()
        if self.player:
            self.player.join()
        self.metrics['cancelled'] = True
        self._mark('finished_seconds')
        self._save_metrics()

    def _fail(self, error):
        if self.error is None:
            self.error = error
        self.stopped.set()
        if self.cancel_playback:
            self.cancel_playback()
        self.backend.interrupt()

    def _generate(self):
        encoder = None
        output = None
        try:
            while not self.stopped.is_set():
                try:
                    text = self.text_queue.get(timeout=.1)
                except Empty:
                    continue
                if text is None:
                    break
                self.metrics['utterances'] += 1
                self._mark('first_tts_request_seconds')
                for samples in self.backend.iter_audio(text):
                    if self.stopped.is_set():
                        break
                    samples = np.asarray(samples, dtype=np.float32).ravel()
                    if not samples.size:
                        continue
                    if not np.isfinite(samples).all():
                        raise ValueError('TTS returned non-finite audio')
                    self._mark('first_audio_seconds')
                    pcm = np.rint(np.clip(samples, -1, 1) * 32767).astype('<i2').tobytes()
                    if self.output_path is not None and output is None:
                        self.output_path.parent.mkdir(parents=True, exist_ok=True)
                        encoder = lameenc.Encoder()
                        encoder.set_channels(1)
                        encoder.set_in_sample_rate(24000)
                        encoder.set_bit_rate(96)
                        encoder.set_quality(2)
                        output = self.partial_path.open('wb')
                    if output is not None:
                        output.write(encoder.encode(pcm))
                        output.flush()
                    self.metrics['chunks'] += 1
                    self.metrics['samples'] += samples.size
                    if self.play:
                        self._put(self.audio_queue, pcm)
            if self.metrics['utterances'] and not self.metrics['samples'] and not self.stopped.is_set():
                raise RuntimeError('TTS returned no audio')
        except Exception as error:
            self._fail(error)
        finally:
            try:
                if output is not None:
                    output.write(encoder.flush())
                    output.close()
                    if not self.stopped.is_set():
                        self.partial_path.replace(self.output_path)
            except Exception as error:
                if output is not None:
                    output.close()
                self._fail(error)
            self._mark('synthesis_done_seconds')
            self.generated.set()

    def _play(self):
        stream = None
        try:
            while not self.stopped.is_set():
                try:
                    pcm = self.audio_queue.get(timeout=.1)
                except Empty:
                    if self.generated.is_set():
                        break
                    continue
                if stream is None:
                    factory = self.player_factory
                    if factory is None:
                        import sounddevice as sd
                        factory = sd.RawOutputStream
                    stream = factory(samplerate=24000, channels=1, dtype='int16')
                    stream.start()
                if not getattr(stream, 'metric_name', None):
                    self._mark('first_playback_seconds')
                if stream.write(pcm):
                    self.metrics['underflows'] += 1
                if getattr(stream, 'metric_name', None):
                    self._mark(stream.metric_name)
        except Exception as error:
            self._fail(error)
        finally:
            if stream is not None:
                try:
                    stream.abort() if self.stopped.is_set() else stream.stop()
                except Exception as error:
                    self._fail(error)
                finally:
                    try:
                        stream.close()
                    except Exception as error:
                        self._fail(error)

    def _save_metrics(self):
        self.metrics['audio_seconds'] = round(self.metrics['samples'] / 24000, 3)
        for name, start, end in (
            ('text_buffer_seconds', 'first_text_seconds', 'first_segment_seconds'),
            ('tts_first_chunk_seconds', 'first_tts_request_seconds', 'first_audio_seconds'),
            ('playback_start_seconds', 'first_audio_seconds', 'first_playback_seconds'),
        ):
            if start in self.metrics and end in self.metrics:
                self.metrics[name] = round(self.metrics[end] - self.metrics[start], 3)
        if self.error:
            self.metrics['error'] = str(self.error)
        if self.output_path is not None:
            self.output_path.parent.mkdir(parents=True, exist_ok=True)
            self.output_path.with_suffix('.json').write_text(
                json.dumps(self.metrics, ensure_ascii=False, indent=2), encoding='utf-8',
            )

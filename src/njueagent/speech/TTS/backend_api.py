"""Cloud TTS adapted to the existing 24 kHz mono PCM speech pipeline."""

from __future__ import annotations

import argparse
import atexit
import base64
import binascii
import json
import math
import os
from pathlib import Path
from threading import Event, Lock
from urllib.parse import quote
from uuid import uuid4

import httpx
import lameenc
import numpy as np

from .utils import play_audio

VOLCENGINE_URL = "https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{voice_id}/streaming"
VOLCENGINE_VOICE = "multi_male_m191_v3_uranus_bigtts"
VOLCENGINE_MODEL = "doubao-seed-tts-3.0"
VOLCENGINE_FINAL_REASON = "TTS_STREAM_FINAL_REASON_CLOSED"
VOLCENGINE_ERROR_CODES = frozenset("""
    invalid_parameters missing_required_field invalid_voice_id invalid_voice_settings
    unsupported_model text_too_long empty_text invalid_text invalid_output_format
    bad_request malformed_json invalid_content_type request_too_large invalid_api_key
    missing_api_key invalid_authorization_header unauthorized insufficient_credits
    forbidden insufficient_permissions voice_access_denied model_access_denied
    voice_not_found model_not_found pronunciation_dictionary_not_found
    rate_limit_exceeded concurrent_limit_exceeded internal_error
""".split())


class TTS:
    """Volcengine Doubao TTS 3.0, with optional OpenAI Speech compatibility.

    The service serializes utterances. Each request has its own cancellation
    event so cancelling one turn does not poison the next conversation turn.
    """

    def __init__(self, parser: argparse.ArgumentParser):
        args, _ = self.add_extra_arguments(parser).parse_known_args()
        self.provider = args.tts_provider
        self.url = args.tts_api_url.strip() or (VOLCENGINE_URL if self.provider == "volcengine" else "")
        self.model = args.tts_model.strip() or (VOLCENGINE_MODEL if self.provider == "volcengine" else "")
        self.voice = args.tts_voice.strip() or (VOLCENGINE_VOICE if self.provider == "volcengine" else "")
        self.language = args.tts_language.strip() or "zh"
        self.first_chunk_chars = args.tts_first_chunk_chars
        if self.first_chunk_chars != 0 and not 8 <= self.first_chunk_chars <= 100:
            raise ValueError('TTS_FIRST_CHUNK_CHARS must be 0 (disabled) or between 8 and 100')
        self.play_enabled = args.play
        self.api_key = os.getenv("VOLCENGINE_TTS_API_KEY" if self.provider == "volcengine" else "TTS_API_KEY", "").strip()
        if self.provider not in {"volcengine", "openai"}:
            raise ValueError("TTS_PROVIDER must be volcengine or openai")
        if self.provider == "volcengine":
            if not self.api_key:
                raise ValueError("Configure VOLCENGINE_TTS_API_KEY in .env; Doubao TTS 3.0 requires an API Key")
            if self.url.count("{voice_id}") != 1:
                raise ValueError("TTS_API_URL for Doubao TTS 3.0 must contain one {voice_id} path placeholder")
            self.url = self.url.replace("{voice_id}", quote(self.voice, safe=""))
        elif not self.api_key or not self.url or not self.voice:
            raise ValueError("Configure TTS_API_KEY, TTS_API_URL and TTS_VOICE in .env")
        url = httpx.URL(self.url)
        if url.scheme not in {"http", "https"} or not url.host or url.userinfo:
            raise ValueError("TTS_API_URL must be an HTTP(S) endpoint without embedded credentials")
        if self.provider == "openai" and not self.model:
            raise ValueError("Configure TTS_MODEL for the selected Speech API provider")
        if not math.isfinite(args.tts_timeout) or args.tts_timeout <= 0:
            raise ValueError("TTS_TIMEOUT_SECONDS must be a positive finite number")
        self.client = httpx.Client(timeout=args.tts_timeout, follow_redirects=False)
        self._lock = Lock()
        self._active = None
        atexit.register(self.close)

    def add_extra_arguments(self, parser):
        parser.add_argument("--tts-provider", choices=("volcengine", "openai"),
                            default=os.getenv("TTS_PROVIDER", "volcengine"))
        parser.add_argument("--tts-api-url", default=os.getenv("TTS_API_URL", ""),
                            help="Full speech endpoint URL; Doubao 3.0 uses a {voice_id} path placeholder")
        parser.add_argument("--tts-model", default=os.getenv("TTS_MODEL", ""))
        parser.add_argument("--tts-voice", "--spk-name", dest="tts_voice",
                            default=os.getenv("TTS_VOICE", ""), help="Cloud provider voice name")
        parser.add_argument("--tts-language", default=os.getenv("TTS_LANGUAGE", "zh"),
                            help="Doubao 3.0 language_code, such as zh, en or auto")
        parser.add_argument("--tts-timeout", type=float,
                            default=os.getenv("TTS_TIMEOUT_SECONDS", "15"),
                            help="Connection/read inactivity timeout in seconds")
        parser.add_argument("--tts-first-chunk-chars", type=int,
                            default=os.getenv("TTS_FIRST_CHUNK_CHARS", "32"),
                            help="Opening speech segment length (8-100); 0 waits for normal sentences")
        parser.add_argument("--play", action="store_true", default=False)
        return parser

    def _request(self, text):
        headers = {"User-Agent": "NJUEduAgent-TTS"}
        if self.provider == "volcengine":
            headers.update({
                "X-Api-Key": self.api_key,
                "X-Request-Id": str(uuid4()),
            })
            return {"headers": headers, "json": {
                "text": text, "model_id": self.model, "language_code": self.language,
                "output_format": {"format": "pcm", "sample_rate": 24000},
            }}
        headers["Authorization"] = f"Bearer {self.api_key}"
        return {"headers": headers, "json": {
            "model": self.model, "voice": self.voice, "input": text,
            "response_format": "pcm",
        }}

    def _audio_bytes(self, response, cancelled):
        if self.provider == "openai":
            content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
            if content_type and content_type not in {"application/octet-stream", "audio/pcm", "audio/x-pcm"}:
                raise RuntimeError("TTS API must return raw 24 kHz mono PCM16, not JSON or encoded audio")
            yield from response.iter_bytes(chunk_size=4096)
            return

        # TTS 3.0 JSONL events can span transport chunks or share one chunk.
        response.encoding = "utf-8"
        ready = False
        for line in response.iter_lines():
            if cancelled.is_set():
                return
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                raise RuntimeError("Volcengine returned an invalid JSON audio frame") from None
            if not isinstance(event, dict) or not isinstance(event.get("event"), str):
                raise RuntimeError("Volcengine TTS 3.0 audio frame is missing an event type")
            kind = event["event"]
            if kind == "error":
                raise self._provider_error(event)
            if kind == "ready":
                ready = True
            elif kind == "alignment":
                continue
            elif kind == "audio":
                if not ready:
                    raise RuntimeError("Volcengine sent audio before the ready event")
                data = event.get("audio")
                if not isinstance(data, str):
                    raise RuntimeError("Volcengine returned invalid Base64 audio")
                try:
                    chunk = base64.b64decode(data, validate=True)
                except (binascii.Error, ValueError):
                    raise RuntimeError("Volcengine returned invalid Base64 audio") from None
                yield chunk
            elif kind == "final":
                if not ready or event.get("is_final") is not True or event.get("reason") != VOLCENGINE_FINAL_REASON:
                    raise RuntimeError("Volcengine TTS 3.0 returned an unsuccessful final event")
                return
            else:
                raise RuntimeError("Volcengine TTS 3.0 returned an unknown stream event")
        if not cancelled.is_set():
            raise RuntimeError("Volcengine audio stream ended before the final event")

    @staticmethod
    def _provider_error(event, status=None):
        # Only echo documented error codes, never provider messages or input text.
        error = event.get("error") if isinstance(event, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        if not isinstance(code, str) or code not in VOLCENGINE_ERROR_CODES:
            code = "provider_error"
        detail = f"HTTP {status}, {code}" if status is not None else code
        return RuntimeError(f"Volcengine TTS 3.0 failed ({detail}); check API Key, 3.0 voice permissions, model and quota")

    def iter_audio(self, text: str):
        """Yield new float samples from streamed little-endian signed PCM16."""
        if not text.strip():
            raise ValueError("Text to synthesize must not be empty")
        cancelled = Event()
        with self._lock:
            self._active = (cancelled, None)
        pending = b""
        received = False
        try:
            with self.client.stream("POST", self.url, **self._request(text)) as response:
                with self._lock:
                    self._active = (cancelled, response)
                if cancelled.is_set():
                    return
                if not response.is_success:
                    if self.provider == "volcengine":
                        # Bound diagnostic reads and discard any returned input/secret text.
                        body = bytearray()
                        for part in response.iter_bytes(chunk_size=4096):
                            body.extend(part)
                            if len(body) > 65536:
                                break
                        try:
                            error = json.loads(body)
                        except (ValueError, UnicodeError):
                            error = None
                        raise self._provider_error(error, response.status_code)
                    # Do not echo provider error bodies (which can contain inputs or secrets).
                    raise RuntimeError(f"TTS API failed (HTTP {response.status_code}); check endpoint, credentials, model and quota")
                for chunk in self._audio_bytes(response, cancelled):
                    if cancelled.is_set():
                        return
                    pending += chunk
                    end = len(pending) - len(pending) % 2
                    if end:
                        samples = np.frombuffer(pending[:end], dtype="<i2").astype(np.float32) / 32768.0
                        pending = pending[end:]
                        received = True
                        yield samples
                if not cancelled.is_set():
                    if pending:
                        raise RuntimeError("TTS API returned an incomplete PCM16 sample")
                    if not received:
                        raise RuntimeError("TTS API returned no audio")
        except (httpx.HTTPError, httpx.StreamError) as exc:
            if not cancelled.is_set():
                raise RuntimeError(f"TTS API connection failed ({type(exc).__name__}); check connectivity and TTS_TIMEOUT_SECONDS") from exc
        finally:
            with self._lock:
                self._active = None

    def interrupt(self):
        with self._lock:
            active = self._active
            if active is not None:
                active[0].set()
        if active is not None and active[1] is not None:
            active[1].close()

    def close(self):
        self.interrupt()
        self.client.close()
        atexit.unregister(self.close)

    def synthesize(self, text: str, stream: bool = False, output_file: str | None = None) -> str | None:
        from ..streaming import SentenceBuffer, StreamingSpeech

        if not text.strip():
            raise ValueError("Text to synthesize must not be empty")
        if stream:
            speech = StreamingSpeech(self, output_file, play=self.play_enabled)
            try:
                speech.feed(text)
                return speech.finish()
            except BaseException:
                speech.cancel()
                raise

        # Non-streaming playback still collects all audio; export is optional.
        sentences = SentenceBuffer()
        chunks = [chunk for sentence in sentences.feed(text) + sentences.flush()
                  for chunk in self.iter_audio(sentence)]
        if not chunks:
            raise RuntimeError("TTS API returned no audio")
        samples = np.concatenate(chunks)
        output = None
        if output_file is not None:
            encoder = lameenc.Encoder()
            encoder.set_channels(1)
            encoder.set_in_sample_rate(24000)
            encoder.set_bit_rate(96)
            encoder.set_quality(2)
            pcm = np.rint(np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
            output = Path(output_file).expanduser().resolve()
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(encoder.encode(pcm) + encoder.flush())
        if self.play_enabled:
            play_audio([samples])
        return str(output) if output is not None else None

"""Volcengine ASR WebSocket framing (v1, big-endian, gzip/JSON)."""

from dataclasses import dataclass
import gzip
import io
import json
import struct
import zlib

MAX_PAYLOAD = 2 * 1024 * 1024


class ASRError(RuntimeError):
    """A safe diagnostic that never includes provider bodies or credentials."""


def request_frame(payload: bytes, sequence: int, *, audio=False, final=False) -> bytes:
    compressed = gzip.compress(payload)
    flags = 3 if final else 1
    header = bytes((0x11, ((2 if audio else 1) << 4) | flags,
                    0x01 if audio else 0x11, 0))
    return header + struct.pack('>iI', -sequence if final else sequence, len(compressed)) + compressed


@dataclass(frozen=True)
class Response:
    payload: dict
    final: bool

    @property
    def text(self) -> str | None:
        result = self.payload.get('result')
        if isinstance(result, list):
            result = result[0] if result else None
        if result is None:
            return None  # Acknowledgements don't erase the transcript.
        if not isinstance(result, dict):
            raise ASRError('ASR 返回的识别结果格式无效。')
        text = result.get('text')
        if text is not None and not isinstance(text, str):
            raise ASRError('ASR 返回的识别文本格式无效。')
        return text


def parse_response(message: bytes) -> Response:
    if not isinstance(message, bytes) or len(message) < 8:
        raise ASRError('ASR 返回了不完整的二进制响应。')
    version, header_size = message[0] >> 4, (message[0] & 15) * 4
    kind, flags = message[1] >> 4, message[1] & 15
    serialization, compression = message[2] >> 4, message[2] & 15
    if (version != 1 or header_size < 4 or header_size > len(message)
            or kind not in (9, 15) or flags & ~7 or compression not in (0, 1)):
        raise ASRError('ASR 返回了不支持的协议响应。')
    offset = header_size + (4 if flags & 1 else 0) + (4 if flags & 4 else 0)
    if len(message) < offset + (8 if kind == 15 else 4):
        raise ASRError('ASR 响应缺少长度字段。')
    if kind == 15:
        code = struct.unpack_from('>I', message, offset)[0]
        raise ASRError(f'火山 ASR 服务错误（代码 {code}）；请检查权限、资源 ID 和音频格式。')
    size = struct.unpack_from('>I', message, offset)[0]
    raw = message[offset + 4:]
    if size != len(raw) or size > MAX_PAYLOAD or serialization != 1:
        raise ASRError('ASR 响应长度或序列化格式无效。')
    try:
        if compression:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                raw = stream.read(MAX_PAYLOAD + 1)
        if len(raw) > MAX_PAYLOAD:
            raise ValueError('payload too large')
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError('object required')
    except (ValueError, OSError, EOFError, zlib.error):
        raise ASRError('ASR 返回了无效的压缩数据或 JSON。') from None
    code = payload.get('code', 0)
    if code not in (0, 20000000):
        safe_code = str(code) if isinstance(code, int) else 'unknown'
        raise ASRError(f'火山 ASR 识别失败（代码 {safe_code}）。')
    return Response(payload, bool(flags & 2))

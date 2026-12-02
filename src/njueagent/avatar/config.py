"""Validated local settings; credentials never enter the viewer payload."""

from dataclasses import dataclass, field
import math
import os
from pathlib import Path
from urllib.parse import urlsplit


class AvatarError(RuntimeError):
    """An actionable avatar configuration, transport or provider failure."""


@dataclass(frozen=True)
class AvatarSettings:
    boson_key: str = field(repr=False)
    livekit_url: str
    livekit_key: str = field(repr=False)
    livekit_secret: str = field(repr=False)
    image: Path
    avatar_id: str = ""
    duration: int = 1800
    timeout: float = 60
    viewer_timeout: float = 180

    @classmethod
    def from_env(cls, root: Path):
        required = ("BOSON_API_KEY", "LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
        values = {key: os.getenv(key, "").strip() for key in required}
        missing = [key for key, value in values.items() if not value]
        if missing:
            raise AvatarError("请在 .env 配置数字人凭据：" + ", ".join(missing))
        url = urlsplit(values["LIVEKIT_URL"])
        if (url.scheme != "wss" or not url.hostname or url.username or url.password
                or url.port not in (None, 443) or url.path not in ("", "/") or url.query or url.fragment):
            raise AvatarError("LIVEKIT_URL 必须是 wss:// 的 LiveKit 项目地址；自建域名需获 Boson 批准。")
        try:
            duration = int(os.getenv("AVATAR_MAX_SECONDS", "1800"))
            timeout = float(os.getenv("AVATAR_TIMEOUT_SECONDS", "60"))
            viewer_timeout = float(os.getenv("AVATAR_VIEWER_TIMEOUT_SECONDS", "180"))
            if not 1 <= duration <= 3600 or not all(math.isfinite(x) and x > 0 for x in (timeout, viewer_timeout)):
                raise ValueError
        except ValueError:
            raise AvatarError("AVATAR_MAX_SECONDS 应为 1–3600；数字人超时应为有限正数。") from None
        image = Path(os.getenv("AVATAR_IMAGE", "src/njueagent/avatar/assets/dalton.jpg")).expanduser()
        if not image.is_absolute():
            image = root / image
        if not image.is_file():
            raise AvatarError(f"数字人参考图片不存在：{image}")
        return cls(values["BOSON_API_KEY"], values["LIVEKIT_URL"].rstrip("/"),
                   values["LIVEKIT_API_KEY"], values["LIVEKIT_API_SECRET"], image,
                   os.getenv("BOSON_AVATAR_ID", "").strip(), duration, timeout, viewer_timeout)

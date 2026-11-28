"""Small Boson REST adapter. Session creation is deliberately never retried."""

import base64
from io import BytesIO
from urllib.parse import quote

import httpx

from .config import AvatarError


def image_data(path):
    from PIL import Image, UnidentifiedImageError

    if not 0 < path.stat().st_size <= 10 * 1024 * 1024:
        raise AvatarError("数字人图片应在 10 MB 以内。")
    data = path.read_bytes()
    try:
        with Image.open(BytesIO(data)) as image:
            mime = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}.get(image.format)
            if mime is None or min(image.size) < 256:
                raise AvatarError("图片应为 PNG/JPEG/WebP，宽高均至少 256 像素。")
            image.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise AvatarError("参考图片无法解码，请更换有效的人像图片。") from None
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


class BosonClient:
    def __init__(self, settings, *, transport=None):
        self.settings = settings
        self.http = httpx.AsyncClient(
            base_url="https://api.boson.ai/v1/", timeout=settings.timeout,
            headers={"Authorization": f"Bearer {settings.boson_key}"},
            follow_redirects=False, transport=transport,
        )

    async def _request(self, method, path, **kwargs):
        try:
            response = await self.http.request(method, path, **kwargs)
        except httpx.HTTPError:
            raise AvatarError("Boson 连接失败或超时。创建会话不会自动重试；退出后重启，并检查网络。") from None
        if not response.is_success:
            hints = {401: "检查 BOSON_API_KEY", 403: "检查账号权限和试用额度",
                     422: "检查图片、LiveKit 地址、令牌或会话时长", 429: "检查余额、并发容量和限流",
                     503: "服务暂不可用，请稍后重试"}
            # Never echo provider bodies, tokens or raw request errors.
            raise AvatarError(f"Boson 请求失败（HTTP {response.status_code}）；"
                              + hints.get(response.status_code, "请检查 Boson 控制台和请求配置"))
        try:
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError
            return data
        except ValueError:
            raise AvatarError("Boson 返回了无效响应。") from None

    async def upload(self):
        data = await self._request("POST", "avatars", json={
            "name": "John Dalton", "image": image_data(self.settings.image),
        })
        avatar_id = data.get("avatar_id")
        if not isinstance(avatar_id, str) or not avatar_id:
            raise AvatarError("Boson 上传响应缺少 avatar_id。")
        return avatar_id

    async def create(self, avatar_id, room, avatar_identity, agent_identity, token):
        return await self._request("POST", "avatar/sessions", json={
            "model": "higgs-avatar", "avatar_id": avatar_id,
            "output": {"width": 448, "height": 768},
            "max_duration_seconds": self.settings.duration,
            "transport": {"type": "livekit", "audio_source": "data_stream",
                          "url": self.settings.livekit_url, "room_name": room,
                          "participant_token": token, "participant_identity": avatar_identity,
                          "publisher_identity": agent_identity},
        })

    async def release(self, session_id):
        return await self._request("DELETE", "avatar/sessions/" + quote(session_id, safe=""))

    async def close(self):
        await self.http.aclose()

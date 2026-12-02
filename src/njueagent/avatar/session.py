"""Own one Boson session, one LiveKit room and a local conversation window."""

import asyncio
from concurrent.futures import CancelledError, TimeoutError as FutureTimeout
from datetime import timedelta
from threading import Event, Lock, Thread
from uuid import uuid4

from .audio import AvatarAudio, AvatarPlayer
from .client import BosonClient, image_data
from .config import AvatarError


class AvatarSession:
    def __init__(self, settings):
        try:
            from livekit import api, rtc
            from PIL import Image  # noqa: F401
        except ImportError:
            raise AvatarError("请先安装 requirements-avatar.txt 中的数字人依赖。") from None
        self.api, self.rtc = api, rtc
        self.settings = settings
        self.room_name = "dalton-" + uuid4().hex
        self.agent_identity = "dalton-agent"
        self.avatar_identity = "dalton-avatar"
        self.viewer_identity = "dalton-viewer"
        self.loop = asyncio.new_event_loop()
        self.thread = Thread(target=self._run, name="boson-avatar", daemon=True)
        self._ready = Event()
        self._interrupt_lock = Lock()
        self._interrupt_future = None
        self.room = self.audio = self.client = self.viewer = None
        self.session_id = None
        self.fatal = None
        self.closed = False
        self.state = "等待连接"
        self._cleanup_task = None
        self.dialog = None

    def _run(self):
        asyncio.set_event_loop(self.loop)
        self._ready.set()
        self.loop.run_forever()
        pending = asyncio.all_tasks(self.loop)
        for task in pending:
            task.cancel()
        self.loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        self.loop.run_until_complete(self.loop.shutdown_asyncgens())
        self.loop.close()

    def call(self, coroutine, timeout=None):
        if not self.thread.is_alive():
            coroutine.close()
            raise AvatarError("数字人连接尚未启动或已经关闭。")
        future = asyncio.run_coroutine_threadsafe(coroutine, self.loop)
        try:
            return future.result(timeout=timeout or self.settings.timeout + 5)
        except KeyboardInterrupt:
            future.cancel()
            raise
        except FutureTimeout:
            future.cancel()
            raise AvatarError("数字人连接等待超时，请检查网络或重新启动。") from None
        except CancelledError:
            raise AvatarError("数字人播放已取消。") from None
        except AvatarError:
            raise
        except Exception:
            raise AvatarError("数字人连接失败，请检查 LiveKit 项目地址、密钥及网络。") from None

    def token(self, identity):
        is_avatar = identity == self.avatar_identity
        is_agent = identity == self.agent_identity
        return (self.api.AccessToken(self.settings.livekit_key, self.settings.livekit_secret)
                .with_identity(identity)
                .with_grants(self.api.VideoGrants(
                    room_join=True, room=self.room_name, can_publish=is_avatar,
                    can_subscribe=not is_avatar, can_publish_data=is_avatar or is_agent,
                    can_publish_sources=["camera", "microphone"] if is_avatar else None,
                ))
                .with_ttl(timedelta(seconds=self.settings.duration + self.settings.viewer_timeout + 300))
                .to_jwt())

    def viewer_config(self):
        if self.closed or self.fatal:
            raise AvatarError("数字人会话已结束，请重新启动。")
        return {"url": self.settings.livekit_url, "token": self.token(self.viewer_identity),
                "avatarIdentity": self.avatar_identity, "interactive": self.dialog is not None}

    def viewer_action(self, action, data):
        if self.closed or self.fatal or self.dialog is None:
            raise AvatarError("数字人会话已结束。")
        return self.call(self.dialog.action(action, data))

    def start(self):
        from .viewer import ViewerServer

        image_data(self.settings.image)  # validate locally before any external call
        self.thread.start()
        self._ready.wait()
        try:
            self.call(self._connect())
            self.viewer = ViewerServer(self.settings.image, self.viewer_config, self.viewer_status,
                                       self.viewer_action if self.dialog else None)
            self.viewer.start()
            print(f"[数字人窗口] {self.viewer.url}", flush=True)
            print("在浏览器打开地址，点击「连接道尔顿」，即可在网页语音或文字提问。", flush=True)
            self.call(self._start_avatar(), self.settings.viewer_timeout + 2 * self.settings.timeout + 10)
            print("[数字人就绪] 回答将在浏览器中同步播放声音与画面。Ctrl+C 可中断本轮。", flush=True)
        except BaseException:
            self.close()
            raise

    def viewer_status(self):
        return {"state": self.state, "ended": self.closed or bool(self.fatal), "error": self.fatal,
                "dialog": self.dialog.snapshot() if self.dialog else None}

    async def _connect(self):
        self.client = BosonClient(self.settings)
        self.room = self.rtc.Room()
        self.viewer_joined = asyncio.Event()

        @self.room.on("participant_connected")
        def joined(participant):
            if participant.identity == self.viewer_identity:
                self.viewer_joined.set()

        @self.room.on("participant_disconnected")
        def left(participant):
            if participant.identity == self.viewer_identity:
                self.viewer_joined.clear()
            if self.session_id and participant.identity in (self.viewer_identity, self.avatar_identity):
                self._lost("数字人或观看窗口已断开，请退出后重新启动。")

        @self.room.on("disconnected")
        def disconnected(*_):
            if not self.closed:
                self._lost("数字人连接已断开，请退出后重新启动。")

        await self.room.connect(self.settings.livekit_url, self.token(self.agent_identity))
        self.audio = AvatarAudio(self.room, self.avatar_identity, self.settings.timeout)

    def _lost(self, message):
        if self.closed or self.fatal:
            return
        self.fatal = message
        self.state = "已断开"
        self._cleanup_task = asyncio.create_task(self._release_remote())

    async def _start_avatar(self):
        try:
            await asyncio.wait_for(self.viewer_joined.wait(), self.settings.viewer_timeout)
        except TimeoutError:
            raise AvatarError("等待浏览器连接超时；请打开数字人地址并点击连接。") from None
        self.state = "正在准备道尔顿"
        avatar_id = self.settings.avatar_id or await self.client.upload()
        if not self.viewer_joined.is_set():
            raise AvatarError("观看窗口已断开，请重新启动并保持窗口打开。")
        data = await self.client.create(avatar_id, self.room_name, self.avatar_identity,
                                        self.agent_identity, self.token(self.avatar_identity))
        self.session_id = data.get("id")
        if not isinstance(self.session_id, str) or not self.session_id or data.get("status") != "active":
            raise AvatarError("Boson 未返回有效的活跃数字人会话。")
        # REST can return before the room SDK dispatches participant events.
        for _ in range(int(self.settings.timeout * 10)):
            if self.fatal or not self.viewer_joined.is_set():
                raise AvatarError("数字人初始化时连接已断开。")
            if self.avatar_identity in self.room.remote_participants:
                break
            await asyncio.sleep(.1)
        else:
            raise AvatarError("Boson 数字人未加入房间，请检查 LiveKit 权限及网络。")
        self.state = "已连接 · 可以开始对话"
        if self.dialog:
            self.dialog.ready()

    async def begin_audio(self):
        if self._interrupt_future is not None:
            await asyncio.wrap_future(self._interrupt_future)
        if self.fatal or self.closed:
            raise AvatarError(self.fatal or "数字人会话已关闭。")
        if self.avatar_identity not in self.room.remote_participants:
            raise AvatarError("数字人已离开房间，请重新启动。")
        await self.audio.begin()

    async def write_audio(self, pcm):
        if self.fatal:
            raise AvatarError(self.fatal)
        await self.audio.write(pcm)

    def player_factory(self, *, samplerate, channels, dtype):
        if (samplerate, channels, dtype) != (24000, 1, "int16"):
            raise AvatarError("数字人输入必须为单声道 24 kHz PCM16。")
        return AvatarPlayer(self)

    def interrupt(self):
        if self.audio is None or not self.thread.is_alive() or self.closed:
            return
        with self._interrupt_lock:
            if self._interrupt_future is None or self._interrupt_future.done():
                self._interrupt_future = asyncio.run_coroutine_threadsafe(self.audio.abort(), self.loop)

    async def _release_remote(self):
        if self.audio is not None:
            await self.audio.abort()
        session_id, self.session_id = self.session_id, None
        if session_id:
            try:
                await self.client.release(session_id)
            except AvatarError as error:
                print(f"[数字人释放提示] {error}", flush=True)
        if self.room is not None:
            # This uniquely named room belongs to this process. Deleting it also
            # ends an orphan avatar if the create response was lost in transit.
            try:
                async with self.api.LiveKitAPI(self.settings.livekit_url, self.settings.livekit_key,
                                              self.settings.livekit_secret) as api:
                    await asyncio.wait_for(api.room.delete_room(self.api.DeleteRoomRequest(room=self.room_name)), 8)
            except Exception:
                print("[数字人释放提示] 未确认房间删除；Boson 会在会话时限到达后自动释放。", flush=True)
            await self.room.disconnect()

    async def _close(self):
        try:
            if self.dialog:
                await self.dialog.close()
            if self._cleanup_task:
                await self._cleanup_task
            else:
                await self._release_remote()
        finally:
            if self.client is not None:
                await self.client.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.state = "会话已结束"
        try:
            if self.thread.is_alive():
                self.call(self._close(), self.settings.timeout + 20)
        except AvatarError as error:
            print(f"[数字人关闭提示] {error}", flush=True)
        finally:
            if self.viewer is not None:
                self.viewer.close()
            if self.thread.is_alive():
                self.loop.call_soon_threadsafe(self.loop.stop)
                self.thread.join(timeout=5)
            elif not self.loop.is_closed():
                self.loop.close()

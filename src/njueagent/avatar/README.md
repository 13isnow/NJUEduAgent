# 道尔顿实时数字人

将已有的模型回答、豆包 TTS 语音接到 Boson Higgs Avatar。默认使用用户提供的道尔顿
参考照片 `assets/dalton.jpg`（1139×1536 JPEG，保留原始图片，不重新压缩）。
数字人外观以该参考照片为基础，口型和画面效果需通过实际生成结果验证。

## 安装与启动

以下命令在项目根目录执行；使用现有 `.venv-tts`：

```bash
uv pip install --python .venv-tts/bin/python -r requirements-avatar.txt
./start-avatar.command
```

首次准备整个环境时，按 `../speech/README.md` 安装聊天与语音依赖，再安装本包依赖。
只需要 LiveKit 的 Python 传输 SDK；不需要替换现有模型，不安装 LiveKit Agents 或它的 OpenAI 依赖。

在已有 `.env` 中补充以下字段，不要覆盖原来的模型和豆包凭据：

```dotenv
BOSON_API_KEY=你的Boson密钥
LIVEKIT_URL=wss://你的项目.livekit.cloud
LIVEKIT_API_KEY=你的LiveKit项目Key
LIVEKIT_API_SECRET=你的LiveKit项目Secret
AVATAR_IMAGE=src/njueagent/avatar/assets/dalton.jpg
BOSON_AVATAR_ID=
AVATAR_MAX_SECONDS=1800
AVATAR_TIMEOUT_SECONDS=60
AVATAR_VIEWER_TIMEOUT_SECONDS=180
```

Boson 账号需要可用额度；新账号应先领取试用额度。使用你自己的 LiveKit Cloud 项目。
自建 LiveKit 域名需要 Boson 批准。`BOSON_AVATAR_ID` 留空时，首次连接自动上传参考图；
Boson 对同账号的相同图片去重，返回已有 ID。也可以填写账号已有的自定义头像 ID。
提供 ID 时，浏览器连接前显示的静态参考图仍来自 `AVATAR_IMAGE`，应与这个 ID 保持一致。
相对图片路径始终以项目根目录为基准。PNG/JPEG/WebP，≤10 MB，宽高各至少 256 px。

终端会显示一个仅绑定 `127.0.0.1` 的浏览器地址（含 `#` 后的临时访问凭证）。
打开完整地址，点击「连接道尔顿」，页面显示就绪后点击「开始说话」，允许麦克风权限，
说完点击「结束录音并发送」。也支持直接输入文字。无需终端输入。
页面不展示识别文字与回答文本，也不展示画像底部的信息栏。
浏览器交互默认启用流式回答，语音识别复用现有火山 ASR（无需额外添加 `--stt`）。
音频和视频一起从 Boson
数字人轨道播放，Python 不再同时通过本机声卡播放原始 TTS 音频。

```bash
./start-avatar.command              # 网页麦克风与文字提问
./start-avatar.command --prompt "你是怎样提出原子学说的？"
./start-avatar.command --prompt "请介绍你自己。" --no-tts-stream  # 单次完整回答
```

Windows / 手动启动：

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD\deepagents\libs\deepagents"
.\.venv-tts\Scripts\python.exe harness.py --tts --avatar
```

网页「停止回答」取消合成并清空数字人的待播音频；「结束会话」或终端 `Ctrl+C`
释放 Boson 资源和本次独占的 LiveKit 房间。关闭数字人网页也会释放远端会话；再使用时重新启动。
播放完成依赖数字人返回的 `lk.playback_finished` 通知，而不是音频上传结束或固定计时。
默认会话上限 1800 秒（包含等待/空闲时间），可在 1–3600 内调整，到期需要重新启动。
创建请求不自动重试，避免网络超时后重复创建收费会话；清理时删除本次随机命名的房间，
同时让创建响应丢失时的孤立数字人离开。断网导致清理失败时会提示，服务端时限作为兜底。

## 接口与播放链路

```text
网页麦克风 → AudioWorklet 16 kHz 单声道 PCM16 → 本地鉴权接口 → 现有火山 ASR
识别后的问题 / 网页文字 → 现有 Agent → 中文回复分段 → 现有豆包 TTS
       → 24 kHz / 单声道 / PCM16 → LiveKit 数据流 → Boson 数字人
       → 同一浏览器媒体元素播放同步的声音和画面
```

- `POST /v1/avatars`：上传原图的 data URI，获得 `avatar_id`。
- `POST /v1/avatar/sessions`：创建 `higgs-avatar` 实时会话（448×768，按服务规则居中裁剪）。
- `lk.audio_stream`：定向发送 PCM，带 `sample_rate=24000`、`num_channels=1`；
  流结束标记对应本轮回答结束。遵循 LiveKit 官方 Avatar 音频协议。
- `lk.playback_finished` / `lk.clear_buffer`：播放完成回执与取消；不接受其他参与者的完成通知。
- `DELETE /v1/avatar/sessions/{id}`：退出释放会话。

终端的「数字人音频开始发送」仅表示第一包音频已交给传输层，不冒充端到端播放延迟。
本地合成队列有界，发送音频最多比实时时钟提前约一秒。超时、断开或无法确认取消时
停止当前回答；不会偷偷切回本地声音造成重复或失步。

本地网页只拿到当前房间的只读观看令牌，不包含 Boson 密钥或 LiveKit 项目密钥。
观看者不能向 LiveKit 发布音频、视频或数据。麦克风通过本地鉴权接口流式发送到 ASR，
不保存录音文件；限制单包 200 ms、单轮默认 60 秒，并校验顺序和录音 ID，防止旧录音串入下一轮。
切走标签页会取消录音，识别失败不会把半句文字交给模型。浏览器需支持 AudioWorklet
（建议 Chrome / Edge）并允许本机地址使用麦克风。ASR 未配置时页面仍可文字提问。
浏览器 SDK 2.15.6 已随项目保存于 `web/vendor/`，保留 Apache-2.0 LICENSE；运行不依赖 CDN。
本功能为本机原型；远程部署需要另行实现用户认证与服务端会话管理。

## 连续语音对话模式

保留原来的「手动对话」界面，并新增独立的「连续对话」面板。在连接前选择「连续对话」，
点击「连接道尔顿」并允许麦克风访问，即会开始以下循环：

1. 使用现有 TTS / Boson 链路准确播放开场白：「同学们好，我是约翰·道尔顿，很高兴和大家一起交流！」。
2. 收到数字人的实际播放完成回执后，自动聆听学生。无人说话时一直等待，不启动空的 ASR 请求。
3. 检测到语音开始后流式上传音频；连续 **1.5 秒**没有语音时自动结束该问题，并等待 ASR 最终结果。
4. 将最终识别问题交给同一个 Agent 对话上下文，播放回答；收到播放完成回执后继续第 2 步。

无需逐轮点击录音或发送。可随时「暂停对话」/「恢复对话」；「停止回答」会暂停连续模式，
恢复后继续聆听。空闲时可切换回手动模式，文字输入、手动录音、安静待机和全屏功能均保留。
页面不显示问答文字。切到后台会暂停，回到页面后需主动恢复；结束会话会关闭麦克风并释放资源。

语音起止在 AudioWorklet 中按 16 kHz 音频采样计算，使用 20 ms 音量检测帧、80 ms 起声确认和
300 ms 预录缓冲，避免漏掉首字。1.5 秒计时从最近的有声帧开始，短暂停顿后继续说话会重新计时。
采用带噪声底估计的能量检测，可能受持续背景人声/音乐影响；这不是声纹识别或语义判断。
数字人讲话期间禁用麦克风轨道，回答实际结束且输出安静后才重新启用；不支持打断式同时讲话。
单次问题沿用 `ASR_MAX_SECONDS`（默认 60 秒）；达到上限会自动发送。识别为空时继续等待，
网络/识别错误时暂停并显示原因，防止错误重试循环。

开场白直接合成固定台词，不经过模型改写，每个会话最多播放一次。后续问题沿用同一个历史上下文。
手动模式不会自动播放开场白。浏览器只在本地保留有限的音频缓冲，不落盘保存录音。

## 待机动作与清晰度

「安静待机」默认关闭，始终显示服务原始视频。手动开启后，无声音时显示原始参考图，检测到数字人的远端音频时显示实时视频，
短暂停顿保留 650 ms 视频，避免频繁闪切。底层音视频始终在同一元素连续播放，
不暂停视频、不另播 TTS；这属于前端显示处理，不是修改 Boson 的生成动作。
取消勾选可始终观看服务原始视频。

点击画像右上角「全屏」可全屏观看，按 Esc 或点击「退出全屏」恢复。全屏保持人物原始比例，
不拉伸、不裁切，也不更换音视频轨道。浏览器不允许系统全屏时，自动放大至当前窗口，
同样可通过 Esc 或右上角按钮退出。

Boson 实时接口当前仅支持 **448×768**；其他尺寸会返回 `unsupported_output`。
没有公开的表情强度或待机动作参数。页面关闭自适应降档、请求最高视频层，
保留上传原图；这些措施避免额外清晰度损失，不能生成真实的 720p / 1080p 细节。
接口约束见 [创建实时会话](https://docs.boson.ai/api-reference/avatar-realtime/create-a-session)。

## 验证

```bash
PYTHONPATH=src:deepagents/libs/deepagents .venv-tts/bin/python -m unittest tests.test_avatar tests.test_avatar_audio tests.test_avatar_integration tests.test_avatar_dialog -v
.venv-tts/bin/python -m compileall -q harness.py src tests
node --check src/njueagent/avatar/web/viewer.js
node --test tests/test_avatar_pcm.cjs tests/test_avatar_continuous.cjs
git diff --check
```

离线测试覆盖 PCM 内容和顺序、真实播放回执等待、取消及下一轮隔离、REST 请求与错误、
观看令牌权限、网页令牌隔离、网页录音完成/取消/背压/跨轮隔离、浏览器采样率转换，
以及 TTS 的播放路由。连续模式额外验证 1.5 秒断句、首字缓冲、空闲无请求、回答期间禁用收音、
开场白固定台词和播放完成后恢复、旧轮次状态隔离。这些测试不调用收费服务。
配置真实凭据后，需验证：画像身份/口型、中文数字与停顿、长回答、Ctrl+C 后下一轮、
窗口关闭和网络断开时的资源释放。图片、音色、网络和服务负载都会影响实际效果。

参考：[Boson 实时会话](https://docs.boson.ai/models/higgs-avatar/realtime-sessions)、
[上传头像](https://docs.boson.ai/api-reference/avatar-realtime/upload-an-avatar)、
[LiveKit Avatar 音频协议实现](https://docs.livekit.io/reference/python/livekit/agents/voice/avatar/index.html)。

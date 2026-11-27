# 语音交互：火山引擎 Doubao-流式语音识别模型与Doubao-Seed-TTS-3.0模型


## Doubao-流式语音识别模型
语音输入使用Doubao-流式语音识别模型；使用 WebSocket 双向流式优化接口，
说话时持续显示识别结果，按 Enter 结束后将最终文字交给模型。
输入录音和回答语音都只在内存中处理，不自动保存文件。

首先配置api key，接着在终端运行 `./start-tts.command --chat --stt`，
再输入 `/speak` 开始语音提问，看到“请说话”后开始录音，按 Enter 结束并发送，
`Ctrl+C` 取消本次录音。
安装和设备配置、单独测试、权限错误处理见 [ASR 使用说明](STT/README.md)。


## Doubao-Seed-TTS-3.0模型
语音生成使用Doubao-Seed-TTS-3.0模型的 HTTP 流式接口，默认音色为「云舟 3.0」。
模型文字逐步生成，已完成的分段同时交给 TTS 合成和播放，减少等待整段回答的时间。


## 安装与配置
以下命令在项目根目录执行。建议使用 Python 3.11 和独立虚拟环境：

```bash
uv venv --python 3.11 .venv-tts
uv pip install --python .venv-tts/bin/python -r requirements.txt -r requirements-tts-api.txt
cp .env.example .env
```

如果已有 `.env`，直接补充配置，不要覆盖现有个人配置。
云端合成无需安装 ChatTTS、PyTorch 或下载本地语音模型权重。
播放需要系统具备可用音频输出设备；Linux 如提示缺少 PortAudio，需通过系统包管理器安装它。

编辑 `.env`，配置可用的 OpenAI 兼容聊天模型服务：

```dotenv
OPENAI_API_KEY=聊天模型服务的密钥
OPENAI_BASE_URL=聊天模型服务的兼容接口地址
OPENAI_MODEL=该服务实际可用的模型名称
CHAT_PROVIDER=openai
OPENAI_TIMEOUT_SECONDS=90
```

聊天服务地址通常以 `/v1` 结尾。若使用 Ollama，将 `CHAT_PROVIDER` 改为 `ollama`，
并填写其兼容接口地址、已下载的模型名称以及非空占位密钥。
`OLLAMA_KEEP_ALIVE=30m` 仅在 Ollama 模式下生效，用于减少闲置后卸载模型造成的冷启动。
其他兼容服务不会收到此扩展参数。慢速本地模型可适当增加超时，但延长超时本身不会加速推理。

配置语音服务：

```dotenv
TTS_BACKEND=api
TTS_PROVIDER=volcengine
TTS_API_URL=https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{voice_id}/streaming
TTS_MODEL=doubao-seed-tts-3.0
TTS_VOICE=multi_male_m191_v3_uranus_bigtts
TTS_LANGUAGE=zh
VOLCENGINE_TTS_API_KEY=豆包语音控制台的APIKey
TTS_TIMEOUT_SECONDS=15
TTS_FIRST_CHUNK_CHARS=32
```

需要账户具备 TTS 3.0 模型和所选音色的调用权限。语音密钥与聊天模型密钥分别配置。
仅提交 `.env.example`，不要提交填写了真实密钥的 `.env`。
URL 中保留字面的 `{voice_id}`，程序会替换为经过路径编码的音色 ID。
进程环境变量优先于 `.env`，命令行参数优先于对应配置。

## 对话与播放

macOS / Bash：

```bash
./start-tts.command --chat
```

也可以直接运行入口：

```bash
PYTHONPATH=src:deepagents/libs/deepagents .venv-tts/bin/python harness.py --tts --play
```

Windows PowerShell：

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD\deepagents\libs\deepagents"
.\.venv-tts\Scripts\python.exe harness.py --tts --play
```

`--tts` 默认开启流式回答。`/new` 开始新会话，`/quit` 退出；流式生成期间
`Ctrl+C` 取消本轮生成和播放。取消或合成失败也不保存回答音频。
启动脚本和交互入口会配置 UTF-8，便于输入和显示中文。

需要等待整段回答生成后再合成播放时：

```bash
./start-tts.command --chat --no-tts-stream
```

此模式也不自动保存回答音频。

对话角色固定为约翰·道尔顿，以中文回答并按其生活年代约束知识。
请求前固定角色提示并关闭工具调用；显示和朗读前过滤非中文内容、已列出的
时代错位和身份冲突。过滤规则并非完整的史实核查系统，仍需人工检查具体回答。
「云舟 3.0」是角色配音选择，不是对历史人物真实声音的复刻。

## 音色和延迟设置

修改 `.env` 中的 `TTS_VOICE`，或通过 `--tts-voice` / `--spk-name` 临时覆盖：

```bash
./start-tts.command --chat --tts-voice multi_male_m191_v3_uranus_bigtts
```

仅使用账户有权限的 3.0 音色。接口和音色参考
[豆包 TTS 3.0 文档](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh)
及[音色列表](https://docs.volcengine.com/docs/doubao-voice/voice-list-3-0-1?lang=zh)。

首段默认约 32 字，遇到至少 8 字的逗号或冒号分句也可提前发送；
后续按正常句子、最长约 100 字分段。可调整 `TTS_FIRST_CHUNK_CHARS`，
或运行 `./start-tts.command --chat --tts-first-chunk-chars 16`。
允许范围为 8–100，0 表示等待正常句子。较短首段可能增加句中停顿和请求次数。

每轮终端显示模型首字、文字缓冲、TTS 首包及开始播放的耗时；统计仅保留在内存中。
实际首次出声还受模型冷启动、模型推理速度、网络、服务负载及声卡缓冲影响。
流式合成可以减少文字到达后的等待，不能消除模型首字生成前的延迟。

## 显式导出测试

以下独立测试会保存文件；正常对话不执行此导出流程：

```bash
./start-tts.command "我叫约翰·道尔顿，让我们从观察与实验出发。"
```

也可以指定输出位置，只生成文件、不播放：

```bash
PYTHONPATH=src .venv-tts/bin/python -m njueagent.speech.example \
  --text "我认为物质由微小的原子组成。" \
  --output_file outputs/tts-test/doubao.mp3
```

加 `--stream --play` 可边合成边播放并导出。流式导出同时保存 JSON 耗时记录，
中断的导出保留 `.partial.mp3`，不会标记为完整音频。

## 实现与检查

通过 `X-Api-Key` 和独立的 `X-Request-Id` 调用 3.0 HTTP 接口，按 JSONL 事件解析
音频并解码为单声道、24 kHz PCM，直接送入播放器。必须收到成功结束事件才认为合成完成。
不使用旧版 App ID、Access Token 或 `X-Api-Resource-Id`。
当前采用分段 HTTP 请求，未实现 WebSocket 双向流。网络或业务错误不会自动重试或切换厂商。
`TTS_TIMEOUT_SECONDS` 控制连接和读写无进展超时，不是整轮回答的总时限。

仓库基础检查：

```bash
git diff --check
.venv-tts/bin/python -m compileall -q src tests deepagents/libs/deepagents/deepagents
```

语音输入和输出均使用云端 API，无需安装 FunASR 或下载本地模型。
原有本地语音合成后端需要另行准备其依赖。

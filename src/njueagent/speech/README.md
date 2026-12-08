# 交互语音

`from njueagent.speech import InteractiveChat` 是对外入口。包内负责收音、判断开口和句尾、调用 ASR 与 TTS，以及播放时的打断；外部提供模型，不依赖或启动仓库的 `harness.py`。Python 3.11+。当前按整句处理，不做回声消除，建议戴耳机。

## 接入外部模型

```python
from njueagent.speech import InteractiveChat, InteractiveChatCfg, SoundDeviceAudio

async def talk(model):
    # model 只需实现 async def reply(self, text: str) -> str。
    cfg = InteractiveChatCfg()
    chat = InteractiveChat.from_config(model, cfg)
    with SoundDeviceAudio(cfg.audio_io_cfg) as audio:
        await chat.run(audio, spk_name=cfg.tts_cfg.spk_name)
```

用 Deep Agent 时，外部的 `reply` 可调用 `await agent.ainvoke({"messages": [{"role": "user", "content": text}]}, config)` 并取出最终助手消息的可见文本。同一对话复用原有 `thread_id`；语音层不另外维护对话历史，也不会撤销已执行的 agent 工具。

已有自己的组件时，可绕过工厂：`InteractiveChat(asr, tts, vad, detector, model)`。工厂直接创建 `ASRService(cfg.asr_cfg, cfg.audio_io_cfg)` 和 `TTSService(cfg.tts_cfg, cfg.audio_io_cfg)`，无需中间对象。识别协议见 `ASR/base.py`（`await asr.transcribe(pcm) -> str`），合成协议见 `TTS/base.py`。共享音频和事件类型仍在 `data.py`，分层配置见 `interactive_chat_cfg.py`。

## 每次合成的音色

对话 TTS 接口是 `await tts.synthesize(text, spk_name=name) -> bytes`。输出为声卡配置采样率的单声道 PCM16，不是 MP3。ChatTTS 仍使用项目根目录的 `.speaker.json`：名字取该文件中的键，不直接传入嵌入向量。

- 固定音色：`await chat.run(audio, spk_name="已有的键")`，每次 TTS 都会收到这个名字。
- 运行时换音色：传 `spk_name=lambda: settings.current_speaker`。每次准备合成时读取一次；已经开始的那次合成不换音色。
- `"random"` 沿用原有语义：一个 ChatTTS 实例首次使用时采样并按时间戳追加到原音色文件，以后复用。找不到指定名字时该轮报错，不会悄悄换成随机声音。

`STTService().transcribe(path)` 和 `TTSService(parser).synthesize(text, output_file=...)` 仍是同步文件接口；后者也支持传入 `spk_name=`。交互路径不写音频文件，FunASR 使用 16 kHz 波形，ChatTTS 的 24 kHz 输出在播放前重采样。打断不会等待同步推理退出：旧结果会被丢弃，同一引擎的下一次调用等待前一次真正结束。已交给声卡的极短音频可能仍会播完。

## 本地验证

在项目根目录的 PowerShell 中运行。先激活已有的 FunASR / ChatTTS 环境，确保相应权重、中文和英文文本规范化组件已可用。交互所需的额外依赖在 `requirements-interactive.txt` 中。

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m pip install -r src/njueagent/speech/requirements-interactive.txt
python -B -m unittest discover -s src/njueagent/speech/tests -v
python -B -m njueagent.speech --help
python -B -m njueagent.speech --tts_cfg.spk_name random --detector_cfg.interrupt_ms 240
```

最后一条命令会用真实 ASR、TTS 和声卡复述识别结果，便于在接入真实 agent 前验证交互。命令行可按字段路径覆盖配置。默认以 60 ms 连续人声确认开口、600 ms 连续静音确认句尾；回复期间需要 200 ms 连续人声才打断。

原有 ChatTTS 权重准备命令（Windows cmd；默认从项目根目录读取 `asset`）：

```bat
hf download 2Noise/ChatTTS ^
  asset/Decoder.safetensors asset/DVAE.safetensors asset/Embed.safetensors asset/Vocos.safetensors ^
  asset/gpt/config.json asset/gpt/model.safetensors ^
  asset/tokenizer/special_tokens_map.json asset/tokenizer/tokenizer_config.json asset/tokenizer/tokenizer.json ^
  --max-workers 1 --local-dir <your_dir>
```

交互服务的 Python 包名为 `njueagent.speech.ASR`；旧路径 `STT/FunASR` 仅存放 Git 子模块，不参与服务装配。

使用chattts时, 建议使用以下命令提前下载模型
```
hf download 2Noise/ChatTTS ^
  asset/Decoder.safetensors asset/DVAE.safetensors asset/Embed.safetensors asset/Vocos.safetensors ^
  asset/gpt/config.json asset/gpt/model.safetensors ^
  asset/tokenizer/special_tokens_map.json asset/tokenizer/tokenizer_config.json asset/tokenizer/tokenizer.json ^
  --max-workers 1 --local-dir <your_dir>
```

示例:

```
python example.py --text "NJUEduAgent 是一个面向大学化学史与化学哲学课程的 AI 教学系统。首个试点场景为南京大学通识课《化学史和化学哲学》。" --backend "backend_chattts"
```


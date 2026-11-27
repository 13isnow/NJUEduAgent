#!/bin/bash
# Double-click in Finder to generate and play a Chinese speech sample.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/src:$PWD/deepagents/libs/deepagents"
export HF_HOME="$PWD/tmp/huggingface"
export OMP_NUM_THREADS=4
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
python_bin="$PWD/.venv-tts/bin/python"
if [[ ! -x "$python_bin" ]]; then
    echo "语音环境尚未安装，请按 src/njueagent/speech/README.md 准备环境。"
    if [[ -t 0 ]]; then read -r -p "按回车关闭。"; fi
    exit 1
fi
if [[ "${1:-}" == "--chat" ]]; then
    shift
    "$python_bin" harness.py --tts --tts-stream --play "$@"
else
    echo "正在初始化语音服务，随后会边生成边播放。"
    "$python_bin" -m njueagent.speech.example \
        --text "${1:-我叫约翰·道尔顿，在曼彻斯特从事教学与自然研究。让我们从观察与实验出发，讨论物质的组成。}" \
        --output_file "$PWD/outputs/tts-test/双击测试.mp3" --play --stream
    echo "测试完成，音频保存在 outputs/tts-test/双击测试.mp3。"
    if [[ -t 0 ]]; then read -r -p "按回车关闭。"; fi
fi

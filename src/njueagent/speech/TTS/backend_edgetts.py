"""
来源: https://github.com/rany2/edge-tts
"""

from pathlib import Path
import argparse
from typing import List

import edge_tts


class TTS:
    def __init__(self, parser: argparse.ArgumentParser):
        args = self.add_extra_arguments(parser).parse_args()
        self.voice = args.voice

    def add_extra_arguments(self, parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
        parser.add_argument("--voice", type=str, default="zh-CN-XiaoxiaoNeural", help="Voice for EdgeTTS")
        return parser

    def synthesize(
        self,
        text: str,
        stream: bool = False,
        output_file: str = "output.mp3",
    ) -> str:
        
        output_path = Path(output_file).resolve()

        communicate = edge_tts.Communicate(text=text, voice=self.voice)
        communicate.save_sync(str(output_path))
        return str(output_path)

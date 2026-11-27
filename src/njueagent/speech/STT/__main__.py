"""Run ASR alone: python -m njueagent.speech.STT [--audio-file input.wav]."""

import argparse

from njueagent.console import configure_console
from .cli import recognize
from .protocol import ASRError
from .service import STTService


def main():
    configure_console()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audio-file', help='16 kHz mono PCM16 WAV')
    parser.add_argument('--list-devices', action='store_true')
    args, _ = parser.parse_known_args()
    if args.list_devices:
        import sounddevice as sd
        print(sd.query_devices())
        return 0
    try:
        service = STTService(parser)
        args = parser.parse_args()
        return 0 if recognize(service, args.audio_file) else 1
    except ASRError as error:
        print(f'[语音配置错误] {error}')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

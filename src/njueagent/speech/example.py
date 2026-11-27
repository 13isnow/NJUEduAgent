if __package__:
    from .TTS import TTSService
else:
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from njueagent.speech.TTS import TTSService

import argparse



def main():
    parser = argparse.ArgumentParser(description="TTS Service")
    parser.add_argument("--backend", dest="tts_backend", type=lambda value: value.removeprefix("backend_"), default=argparse.SUPPRESS, help="Legacy alias for --tts-backend")
    parser.add_argument("--text", type=str, required=True, help="Text to synthesize")
    parser.add_argument("--output_file", type=str, default="output.mp3", help="Output file path")
    parser.add_argument("--stream", action="store_true", help="Generate and play audio incrementally")
    tts_service = TTSService(parser)
    args = parser.parse_args()
    output_file = tts_service.synthesize(text=args.text, output_file=args.output_file, stream=args.stream)
    print(f"Audio saved to: {output_file}")

if __name__ == "__main__":
    main()
